# Lost & Found Management

A campus web application for reporting lost and found items, browsing reports by
location or category, and privately contacting item owners/finders.

**Stack:** Python · Flask · MongoDB Atlas · HTML/CSS/JavaScript

## Problem and solution

Lost items on a college campus are often reported through scattered messages. This application centralizes reports, helps students find matching items, and provides private conversations between users.

```mermaid
flowchart LR
    U[Student] --> F[Flask web app]
    F --> A[Account and session authentication]
    F --> I[Lost and found reports]
    F --> M[Private conversations]
    A --> D[(MongoDB)]
    I --> D
    M --> D
```

| Collection | Purpose |
| --- | --- |
| users | User identity and hashed passwords |
| items | Reports, category, location, description, image and ownership |
| messages | Messages scoped to an item and conversation participants |

The project demonstrates CRUD operations, account management, database integration, and authorization checks. See [application source](app.py) and [automated tests](tests/).

## Features


- Register with an `@nbkrist.org` email address and sign in.
- Report lost or found items with photos and location details.
- Browse, filter, and search reports.
- Remove your own report using the mark-found action.
- Send and receive private messages in separate item/contact threads.

## Technology stack

- Frontend: HTML, CSS, JavaScript, and Jinja templates
- Backend: Python, Flask, Werkzeug
- Database: MongoDB Atlas via Flask-PyMongo

## Local setup

1. Clone the repository and open the project directory.

   ```sh
   git clone https://github.com/Chandana-Sai07/Lost-and-Found-Management.git
   cd Lost-and-Found-Management
   python -m venv .venv
   ```

2. Activate the environment (`.venv\\Scripts\\Activate.ps1` on Windows
   PowerShell, or `source .venv/bin/activate` on macOS/Linux), then install the
   dependencies:

   ```sh
   python -m pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env`. Generate a new secret:

   ```sh
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

   Set `SECRET_KEY` to the generated value and `MONGO_URI` to your own MongoDB
   Atlas connection string **including a database name**. Configure the Atlas
   database user and network access separately. For local HTTP only, keep
   `SESSION_COOKIE_SECURE=false` in your local .env. Never commit real credentials.

4. Run:

   ```sh
   python app.py
   ```

   Open http://127.0.0.1:5000.

## Recruiter walkthrough

| User action | Application routes |
| --- | --- |
| Register or sign in | `/register`, `/login` |
| Browse or report items | `/dashboard`, `/items`, `/add_item`, `/view_lost_items`, `/view_found_items` |
| Resolve a report | `POST /mark_found/<id>` |
| Contact a reporter | `/inbox`, `/conversation/<id>`, `/send_message/<id>` |
| Sign out | `POST /logout` |

The institutional email restriction checks the address suffix; it does not verify ownership of an email account.

**Verification:** [GitHub Actions authentication test run](https://github.com/Chandana-Sai07/Lost-and-Found-Management/actions/runs/53171607325) completed successfully. See the test section below for local checks.

## Authentication and authorization


The application uses email/password authentication and Flask signed-cookie
sessions, not JWT access tokens, refresh tokens, or OAuth.

- `GET /register` renders the registration form; `POST /register` checks the
  institutional email suffix and existing account, hashes the password using
  Werkzeug, and stores the user in MongoDB.
- `GET /login` renders the login form; `POST /login` looks up the email and
  verifies the password with `check_password_hash`. On success, it clears
  any previous session, stores the user ID and username, and redirects to the
  dashboard.
- The browser sends the signed session cookie on subsequent requests. The
  cookie has HttpOnly and SameSite=Lax flags, Secure by default, and an
  eight-hour permanent-session lifetime (Flask refreshes it on activity).
  It contains session data, not passwords; the signature prevents tampering
  but does not encrypt the contents.
- A random per-session CSRF token is included in POST forms and validated by the
  backend; API callers can also supply it in the X-CSRF-Token header.
- Dashboard, reporting, item deletion and message routes require login.
  Item deletion checks ownership. Messaging queries isolate participants per
  item/contact pair; owners choose the recipient from their inbox.
- `POST /logout` validates the CSRF token and clears the session. A GET request
  cannot log the user out.

The institutional email check is a domain restriction, not proof of mailbox
ownership. The project does not implement email verification, password reset,
rate limiting, or server-side session revocation.

## Production deployment

- Set a long randomly generated `SECRET_KEY` and a least-privilege MongoDB
  user/URI as environment variables; don't reuse the previous placeholder key.
  Rotating the signing key invalidates existing cookies.
- Run behind an HTTPS-enabled production WSGI server/reverse proxy, redirect
  HTTP to HTTPS, and keep `SESSION_COOKIE_SECURE=true` (the default).
  The Flask development server is for local use only. Debug mode is disabled.
- The old unrestricted database-debug endpoint has been removed. If credentials
  were committed in the past, rotate them in their provider and inspect history.
- Review dependencies for current security support and configure operational
  controls (rate limiting, backups, monitoring, and email verification) before
  using the application for real users.

## Tests

Install development dependencies and run the regression tests:

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

The tests use an in-memory MongoDB mock; no real Atlas credentials or data are
required.

## Project structure

```text
app.py              Flask routes, sessions, MongoDB operations
templates/          Jinja HTML pages
static/css/         Styles
static/js/          Client-side behavior
static/uploads/     Uploaded item images
tests/              Authentication and authorization regression tests
requirements.txt    Application dependencies
.env.example        Local environment configuration template
```

Author: N. Chandana Sai

---
**Chandana Sai Nagella** · [Portfolio](https://chandana-sai07.github.io/) · [LinkedIn](https://www.linkedin.com/in/chandana-sai-nagella/)
