# py4web App

A minimal, runnable py4web application, ready to deploy to PythonAnywhere.

## Structure

```
apps/myapp/            # your application
  __init__.py          # imports models + controllers (registers routes)
  settings.py          # DB URI, session secret, app name
  common.py            # db, session, cache, flash fixtures
  models.py            # database tables
  controllers.py       # routes/actions
  templates/           # renoir HTML templates
  static/css/          # static assets
wsgi.py                # WSGI entry point (used by PythonAnywhere)
requirements.txt
```

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install py4web
py4web run apps
```

Then open http://127.0.0.1:8000/myapp (and /myapp/tasks, /myapp/api/ping).

On first `run`, py4web asks for an admin password for its dashboard (/_dashboard);
that's separate from your app.

## Deploy to PythonAnywhere

1. **Create the web app.** In the PythonAnywhere "Web" tab, add a new web app and
   choose **Manual configuration** (with the Python version matching your
   virtualenv, e.g. 3.12). Do *not* pick a framework — py4web uses its own WSGI.

2. **Upload this repo.** Either `git clone` your repo into your home directory, or
   use the "Files" page to upload the project. You'll end up with something like
   `/home/<you>/py4web_app/`.

3. **Create a virtualenv and install py4web.**

   ```bash
   mkvirtualenv --python=python3.12 py4web   # or use the "Virtualenvs" page
   pip install py4web
   ```

   Point the web app's **Virtualenv** setting at this virtualenv.

4. **Write the WSGI file.** The web app's "Code" section will show a WSGI file
   path like `/var/www/<you>_pythonanywhere_com_wsgi.py`. Replace its contents
   with:

   ```python
   import sys
   path = "/home/<you>/py4web_app"
   if path not in sys.path:
       sys.path.insert(0, path)

   from py4web.core import wsgi
   application = wsgi(apps_folder=path + "/apps")
   ```

   (This is the same logic as the `wsgi.py` in this repo — the absolute path just
   matches PythonAnywhere's layout.)

5. **Set the working directory** in the web app config to `/home/<you>/py4web_app`.

6. **Reload** the web app and visit `https://<you>.pythonanywhere.com/myapp`.

### Database (optional)

The app defaults to SQLite (`apps/myapp/databases/storage.db`). For a shared
MySQL DB on PythonAnywhere, set the environment variable `MYAPP_DB_URI` in the
web app's config, e.g.:

```
mysql://<you>:<db-password>@<you>.mysql.pythonanywhere-services.com/<you>$default
```

and reload. Set `MYAPP_SESSION_SECRET` to a long random string for production
(the current default is a placeholder).

### Admin dashboard (web2py "admin" equivalent)

The `_dashboard` app gives a web admin interface at `/_dashboard` (error
tickets, app management, an in-browser file editor, and a database admin —
`/dbadmin` — that is the equivalent of web2py's `appadmin`).

It is **disabled by default**. To enable it, set these two environment
variables before the app starts (for PythonAnywhere, put them at the top of
your WSGI file):

```python
os.environ["PY4WEB_DASHBOARD_MODE"] = "full"    # or "readonly"
os.environ["PY4WEB_PASSWORD_FILE"] = "/home/<you>/py4web_app/password.txt"
```

Then create the password file (it stores only a hash):

```bash
cd ~/py4web_app
~/.virtualenvs/py4web_env/bin/py4web set_password --password_file password.txt
```

Reload and visit `https://<you>.pythonanywhere.com/_dashboard`. The database
admin for the `task` table is at
`/_dashboard/dbadmin/myapp/db/task`. Use a strong password — this exposes
file editing and full database access, so keep it locked down.
