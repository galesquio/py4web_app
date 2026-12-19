import os
import sys

# Directory that contains this file and the "apps/" folder.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# Optional: enable the py4web admin dashboard (/_dashboard).
#   PY4WEB_DASHBOARD_MODE: "full" (edit), "readonly" (view only), "none" (off).
#   PY4WEB_PASSWORD_FILE: path to a file containing the hashed admin password
#   (create it with `py4web set_password --password_file password.txt`).
os.environ.setdefault("PY4WEB_DASHBOARD_MODE", "none")
os.environ.setdefault("PY4WEB_PASSWORD_FILE", os.path.join(BASE_DIR, "password.txt"))

# py4web must be installed in the active environment (see requirements.txt).
from py4web.core import wsgi

application = wsgi(apps_folder=os.path.join(BASE_DIR, "apps"))
