import datetime
import os
import re
import unittest
from unittest.mock import patch

import mongomock
from bson.objectid import ObjectId
from werkzeug.security import check_password_hash, generate_password_hash

# Never access a real database during tests.
with patch.dict(os.environ, {
    "SECRET_KEY": "test-only-" + "x" * 32,
    "MONGO_URI": "mongodb://localhost:27017/lost_found_test",
    "SESSION_COOKIE_SECURE": "true",
}):
    import app as application


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.db = mongomock.MongoClient().db
        self.patch = patch.object(application.mongo, "db", self.db)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        application.app.config.update(TESTING=True, PREFERRED_URL_SCHEME="https")
        self.client = application.app.test_client()

    def user(self, name):
        return self.db.users.insert_one({
            "username": name, "email": name + "@nbkrist.org",
            "password": generate_password_hash("password123"),
        }).inserted_id

    def item(self, owner):
        return self.db.items.insert_one({
            "user_id": str(owner), "title": "Phone", "description": "Lost phone",
            "status": "lost", "location": "Lab", "block": "CSE",
            "date_reported": datetime.datetime.now(datetime.timezone.utc),
        }).inserted_id

    def message(self, item_id, sender, receiver, text):
        return self.db.messages.insert_one({
            "item_id": item_id, "sender_id": sender, "receiver_id": receiver,
            "message": text, "read": False,
            "timestamp": datetime.datetime.now(datetime.timezone.utc),
        }).inserted_id

    def token(self, client, path="/login"):
        response = client.get(path)
        self.assertEqual(response.status_code, 200)
        return re.search(rb'name="csrf_token" value="([^"]+)"', response.data)[1].decode()

    def login(self, name, client=None):
        client = client or self.client
        token = self.token(client)
        result = client.post("/login", data={
            "email": name + "@nbkrist.org", "password": "password123",
            "csrf_token": token,
        })
        self.assertEqual(result.status_code, 302)
        self.assertTrue(result.location.endswith("/dashboard"))
        return result

    def test_register_hashes_password_and_rejects_wrong_domain(self):
        token = self.token(self.client, "/register")
        data = {"username": "Student", "email": "student@example.com",
                "password": "password123", "csrf_token": token}
        self.client.post("/register", data=data)
        self.assertEqual(self.db.users.count_documents({}), 0)
        data["email"] = "student@nbkrist.org"
        response = self.client.post("/register", data=data)
        self.assertTrue(response.location.endswith("/login"))
        user = self.db.users.find_one({"email": data["email"]})
        self.assertNotEqual(user["password"], data["password"])
        self.assertTrue(check_password_hash(user["password"], data["password"]))
        self.client.post("/register", data=data)
        self.assertEqual(self.db.users.count_documents({}), 1)

    def test_login_session_cookie_and_logout(self):
        self.user("Alice")
        token = self.token(self.client)
        wrong = self.client.post("/login", data={
            "email": "Alice@nbkrist.org", "password": "wrong", "csrf_token": token,
        })
        self.assertIn(b"Invalid Credentials", wrong.data)
        self.assertTrue(self.client.get("/dashboard").location.endswith("/login"))
        response = self.login("Alice")
        cookies = "; ".join(response.headers.getlist("Set-Cookie"))
        for flag in ("Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(flag, cookies)
        self.assertEqual(self.client.get("/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/logout").status_code, 405)
        self.assertEqual(self.client.post("/logout").status_code, 400)
        token = self.token(self.client, "/dashboard")
        self.assertEqual(self.client.post("/logout", data={"csrf_token": token}).status_code, 302)
        self.assertTrue(self.client.get("/dashboard").location.endswith("/login"))

    def test_csrf_and_debug_endpoint(self):
        self.assertEqual(self.client.post("/login").status_code, 400)
        self.token(self.client)
        self.assertEqual(self.client.post("/login", data={"csrf_token": "bad"}).status_code, 400)
        self.assertEqual(self.client.post("/login", data={"csrf_token": "é"}).status_code, 400)
        self.assertEqual(self.client.get("/test_db").status_code, 404)

    def test_item_ownership(self):
        owner, other = self.user("Owner"), self.user("Other")
        item_id = self.item(owner)
        self.login("Other")
        token = self.token(self.client, "/dashboard")
        self.client.post(f"/mark_found/{item_id}", data={"csrf_token": token})
        self.assertIsNotNone(self.db.items.find_one({"_id": item_id}))
        self.login("Owner")
        token = self.token(self.client, "/dashboard")
        self.client.post(f"/mark_found/{item_id}", data={"csrf_token": token})
        self.assertIsNone(self.db.items.find_one({"_id": item_id}))

    def test_message_participants_and_owner_reply(self):
        owner, alice, bob, visitor = [self.user(name) for name in ("Owner", "Alice", "Bob", "Visitor")]
        item_id = self.item(owner)
        alice_msg = self.message(item_id, alice, owner, "Alice private message")
        bob_msg = self.message(item_id, bob, owner, "Bob private message")
        path = f"/conversation/{item_id}"
        self.login("Alice")
        page = self.client.get(path)
        self.assertIn(b"Alice private message", page.data)
        self.assertNotIn(b"Bob private message", page.data)
        self.assertEqual(self.client.get(path + f"?partner={bob}").status_code, 403)

        self.login("Visitor")
        page = self.client.get(path)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(b"Alice private message", page.data)
        self.assertNotIn(b"Bob private message", page.data)
        token = self.token(self.client, path)
        self.assertEqual(self.client.post(f"/send_message/{item_id}?partner={bob}", data={
            "message": "tampered recipient", "csrf_token": token,
        }).status_code, 403)
        self.assertEqual(self.client.post(f"/mark_message_read/{bob_msg}", data={
            "csrf_token": token,
        }).status_code, 404)

        self.login("Owner")
        inbox = self.client.get("/inbox").data
        self.assertIn(b"Alice private message", inbox)
        self.assertIn(b"Bob private message", inbox)
        self.assertEqual(self.client.get(path).status_code, 302)
        self.assertEqual(self.client.get(path + f"?partner={visitor}").status_code, 403)
        page = self.client.get(path + f"?partner={alice}")
        self.assertIn(b"Alice private message", page.data)
        self.assertNotIn(b"Bob private message", page.data)
        self.assertTrue(self.db.messages.find_one({"_id": alice_msg})["read"])
        self.assertFalse(self.db.messages.find_one({"_id": bob_msg})["read"])
        token = self.token(self.client, path + f"?partner={alice}")
        self.client.post(f"/send_message/{item_id}?partner={alice}", data={
            "message": "Reply for Alice", "csrf_token": token,
        })
        reply = self.db.messages.find_one({"message": "Reply for Alice"})
        self.assertEqual(reply["receiver_id"], alice)


if __name__ == "__main__":
    unittest.main()
