import os
import sys

# Directory that contains this file and the "apps/" folder.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# py4web must be installed in the active environment (see requirements.txt).
from py4web.core import wsgi

application = wsgi(apps_folder=os.path.join(BASE_DIR, "apps"))
