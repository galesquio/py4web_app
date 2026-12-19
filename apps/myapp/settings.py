import os

APP_NAME = "myapp"

# --- Database ---
# Defaults to a local SQLite file under apps/myapp/databases/.
# Override in production with MYAPP_DB_URI, e.g. a MySQL URI on PythonAnywhere.
DB_FOLDER = os.path.join(os.path.dirname(__file__), "databases")
if not os.path.isdir(DB_FOLDER):
    os.makedirs(DB_FOLDER)
DB_URI = os.environ.get("MYAPP_DB_URI", "sqlite://storage.db")
DB_POOL_SIZE = 1

# --- Session ---
# Override with MYAPP_SESSION_SECRET in production.
SESSION_SECRET_KEY = os.environ.get(
    "MYAPP_SESSION_SECRET",
    "3196f1f33b0ffc4568379a2fd00ff00171aed6f57c85a83906a72b125aa56bb7",
)
