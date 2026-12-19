import os

APP_NAME = "myapp"

# --- Database ---
# SQLite for local dev. For production (PostgreSQL), set MYAPP_DB_URI, e.g.:
#   postgres://user:pass@host:5432/dbname
DB_FOLDER = os.path.join(os.path.dirname(__file__), "databases")
if not os.path.isdir(DB_FOLDER):
    os.makedirs(DB_FOLDER)
DB_URI = os.environ.get("MYAPP_DB_URI", "sqlite://storage.db")
DB_POOL_SIZE = 1

# --- Session ---
SESSION_SECRET_KEY = os.environ.get(
    "MYAPP_SESSION_SECRET",
    "3196f1f33b0ffc4568379a2fd00ff00171aed6f57c85a83906a72b125aa56bb7",
)
