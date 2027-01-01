from flask import Flask, render_template, request, redirect, session, url_for, flash, abort
from flask_pymongo import PyMongo
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from bson.objectid import ObjectId
import os
import datetime
import secrets
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)

# Keep secrets out of the repository. Require explicit configuration.
secret_key = os.environ.get("SECRET_KEY", "")
mongo_uri = os.environ.get("MONGO_URI", "")
if len(secret_key) < 32:
    raise RuntimeError("Set SECRET_KEY to a random value of at least 32 characters.")
if not mongo_uri:
    raise RuntimeError("Set MONGO_URI to a MongoDB URI including the database name.")

app.config.update(
    SECRET_KEY=secret_key,
    MONGO_URI=mongo_uri,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Only disable Secure for local HTTP development.
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "true").lower() != "false",
    PERMANENT_SESSION_LIFETIME=datetime.timedelta(hours=8),
)
mongo = PyMongo(app)
if mongo.db is None:
    raise RuntimeError("MONGO_URI must include a database name.")

# A random per-session CSRF token protects POST forms, including login/logout.
def csrf_token():
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_urlsafe(32)
    return session["_csrf_token"]

app.jinja_env.globals["csrf_token"] = csrf_token

@app.before_request
def protect_post_requests():
    if request.method == "POST":
        expected = session.get("_csrf_token")
        submitted = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
        if not expected or not submitted or not secrets.compare_digest(
            expected.encode("utf-8"), submitted.encode("utf-8")
        ):
            abort(400, description="Missing or invalid CSRF token. Reload the page and try again.")

# Upload configuration
UPLOAD_FOLDER = 'static/uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Helper to check allowed image extensions
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.',1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/')
def landing():
    return render_template('landing.html')

@app.route('/items', methods=['GET', 'POST'])
def index():
    query = {}
    if request.method == 'POST':
        status = request.form.get('status')
        keyword = request.form.get('keyword')
        block = request.form.get('block')
        if status and status != "all":
            query["status"] = status
        if block and block != "all":
            query["block"] = block
        if keyword:
            query["$or"] = [{"title": {"$regex": keyword, "$options": "i"}},
                             {"location": {"$regex": keyword, "$options": "i"}}]
    items = list(mongo.db.items.find(query).sort("date_reported", -1))
    # Attach username to each item
    for item in items:
        user = mongo.db.users.find_one({"_id": ObjectId(item["user_id"])});
        item["username"] = user["username"] if user else "Unknown"
    return render_template('index.html', items=items)

# Register
@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        # Enforce email domain restriction
        if email.count('@') != 1 or not email.split('@')[0] or email.split('@')[1].lower() != 'nbkrist.org':
            flash("Registration allowed only with @nbkrist.org email addresses.", "danger")
            return redirect(url_for('register'))
        raw_password = request.form.get('password', '')
        if not username or not raw_password:
            flash("Username and password are required.", "danger")
            return redirect(url_for('register'))
        password = generate_password_hash(raw_password)
        if mongo.db.users.find_one({"email": email}):
            flash("Email already exists!", "danger")
            return redirect(url_for('register'))
        mongo.db.users.insert_one({"username": username, "email": email, "password": password})
        flash("Registration Successful!","success")
        return redirect(url_for('login'))
    return render_template('register.html')

# Login
@app.route('/login', methods=['GET','POST'])
def login():
    if request.method=='POST':
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        user = mongo.db.users.find_one({"email": email})
        if user and check_password_hash(user['password'], password):
            session.clear()
            session.permanent = True
            session['user_id'] = str(user['_id'])
            session['username'] = user['username']
            return redirect(url_for('dashboard'))
        else:
            flash("Invalid Credentials","danger")
    return render_template('login.html')


# Dashboard
@app.route('/dashboard')
def dashboard():
    if 'user_id' in session:
        items = list(mongo.db.items.find().sort("date_reported", -1))
        for item in items:
            user = mongo.db.users.find_one({"_id": ObjectId(item["user_id"])});
            item["username"] = user["username"] if user else "Unknown"
        return render_template('dashboard.html', items=items)
    return redirect(url_for('login'))

# Add Item
@app.route('/add_item', methods=['GET','POST'])
def add_item():
    if 'user_id' in session:
        if request.method=='POST':
            title = request.form['title']
            description = request.form['description']
            status = request.form['status']
            location = request.form['location']
            block = request.form['block']

            file = request.files['image']
            filename = None
            if file and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))

            mongo.db.items.insert_one({
                "user_id": session['user_id'],
                "title": title,
                "description": description,
                "status": status,
                "location": location,
                "block": block,
                "image": filename,
                "date_reported": datetime.datetime.utcnow()
            })
            flash("Item added successfully!", "success")
            return redirect(url_for('dashboard'))
        return render_template('add_item.html')
    return redirect(url_for('login'))

# Logout
@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    return redirect(url_for('landing'))


# View all lost items
@app.route('/view_lost_items')
def view_lost_items():
    items = list(mongo.db.items.find({"status": "lost"}).sort("date_reported", -1))
    for item in items:
        user = mongo.db.users.find_one({"_id": ObjectId(item["user_id"])});
        item["username"] = user["username"] if user else "Unknown"
    return render_template('view_items.html', items=items, title="Lost Items")

# View all found items
@app.route('/view_found_items')
def view_found_items():
    items = list(mongo.db.items.find({"status": "found"}).sort("date_reported", -1))
    for item in items:
        user = mongo.db.users.find_one({"_id": ObjectId(item["user_id"])});
        item["username"] = user["username"] if user else "Unknown"
    return render_template('view_items.html', items=items, title="Found Items")

# Mark item as found
@app.route('/mark_found/<item_id>', methods=['POST'])
def mark_found(item_id):
    if 'user_id' in session:
        if not ObjectId.is_valid(item_id):
            abort(404)
        item = mongo.db.items.find_one({"_id": ObjectId(item_id), "user_id": session['user_id']})
        if item:
            mongo.db.items.delete_one({"_id": ObjectId(item_id), "user_id": session['user_id']})
            flash("Item removed from database as found.", "success")
        else:
            flash("Item not found or unauthorized.", "danger")
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

# ==================== MESSAGING SYSTEM ====================

def message_thread(item_id, user_id, partner_id):
    """Select only the two participants' messages for a given item."""
    return {
        "item_id": item_id,
        "$or": [
            {"sender_id": user_id, "receiver_id": partner_id},
            {"sender_id": partner_id, "receiver_id": user_id},
        ],
    }


def get_thread(item_id):
    """A contact can only talk to the item owner; owners select an existing contact."""
    if not ObjectId.is_valid(item_id):
        abort(404)
    item = mongo.db.items.find_one({"_id": ObjectId(item_id)})
    if not item:
        abort(404)
    current_id = ObjectId(session["user_id"])
    owner_id = ObjectId(item["user_id"])
    requested_partner = request.args.get("partner")
    if current_id == owner_id:
        if not requested_partner:
            # Owners choose the intended recipient through their inbox.
            return item, current_id, None
        if not ObjectId.is_valid(requested_partner):
            abort(404)
        partner_id = ObjectId(requested_partner)
        if partner_id == current_id or not mongo.db.messages.find_one(
            message_thread(item["_id"], current_id, partner_id)
        ):
            abort(403)
    else:
        partner_id = owner_id
        if requested_partner is not None and requested_partner != str(owner_id):
            abort(403)
    return item, current_id, partner_id


@app.route('/inbox')
def inbox():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    current_id = ObjectId(session["user_id"])
    messages = mongo.db.messages.find({
        "$or": [{"sender_id": current_id}, {"receiver_id": current_id}]
    }).sort("timestamp", -1)
    conversations = {}
    for msg in messages:
        item_id = msg["item_id"]
        partner_id = msg["receiver_id"] if msg["sender_id"] == current_id else msg["sender_id"]
        key = (item_id, partner_id)
        if key in conversations:
            continue
        item = mongo.db.items.find_one({"_id": item_id})
        if not item:
            continue  # The original item was removed.
        owner_id = ObjectId(item["user_id"])
        if owner_id not in (current_id, partner_id) or current_id == partner_id:
            continue
        partner = mongo.db.users.find_one({"_id": partner_id}, {"username": 1})
        conversations[key] = {
            "item": item,
            "partner_id": str(partner_id),
            "partner_name": partner["username"] if partner else "Unknown",
            "last_message": msg,
            "unread_count": mongo.db.messages.count_documents({
                "item_id": item_id, "sender_id": partner_id,
                "receiver_id": current_id, "read": False,
            }),
        }
    return render_template('inbox.html', conversations=list(conversations.values()))


@app.route('/conversation/<item_id>')
def conversation(item_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    item, current_id, partner_id = get_thread(item_id)
    if partner_id is None:
        return redirect(url_for('inbox'))

    messages = list(mongo.db.messages.find(
        message_thread(item["_id"], current_id, partner_id)
    ).sort("timestamp", 1))
    mongo.db.messages.update_many({
        "item_id": item["_id"], "sender_id": partner_id,
        "receiver_id": current_id, "read": False,
    }, {"$set": {"read": True}})

    other_user = mongo.db.users.find_one({"_id": partner_id}, {"username": 1, "email": 1})
    users = {}
    for uid in (current_id, partner_id):
        user = mongo.db.users.find_one({"_id": uid}, {"username": 1, "email": 1})
        users[str(uid)] = user or {"username": "Unknown", "email": ""}
    return render_template(
        'conversation.html', item=item, messages=messages, other_user=other_user,
        users=users, partner_id=str(partner_id),
    )


@app.route('/send_message/<item_id>', methods=['POST'])
def send_message(item_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    item, current_id, partner_id = get_thread(item_id)
    if partner_id is None:
        return redirect(url_for('inbox'))

    message_text = request.form.get('message', '').strip()
    if not message_text:
        flash("Message cannot be empty.", "danger")
    else:
        mongo.db.messages.insert_one({
            "item_id": item["_id"],
            "sender_id": current_id,
            "receiver_id": partner_id,
            "message": message_text,
            "timestamp": datetime.datetime.now(datetime.timezone.utc),
            "read": False,
        })
        flash("Message sent successfully!", "success")

    return redirect(url_for('conversation', item_id=item_id, partner=str(partner_id)))


@app.route('/mark_message_read/<message_id>', methods=['POST'])
def mark_message_read(message_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    if not ObjectId.is_valid(message_id):
        abort(404)
    result = mongo.db.messages.update_one({
        "_id": ObjectId(message_id),
        "receiver_id": ObjectId(session["user_id"]),
    }, {"$set": {"read": True}})
    if not result.matched_count:
        abort(404)
    return {"success": True}


if __name__ == '__main__':
    # Never enable the debugger in deployed environments.
    app.run(debug=False)
