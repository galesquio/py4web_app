from py4web import DAL, Session, Cache, Flash
from py4web.core import Fixture
from py4web.utils.auth import Auth
from pydal.tools.tags import Tags

from . import settings

# --- Core fixtures ---
db = DAL(
    settings.DB_URI,
    folder=settings.DB_FOLDER,
    pool_size=settings.DB_POOL_SIZE,
    migrate=True,
)

session = Session(secret=settings.SESSION_SECRET_KEY)
cache = Cache(size=1000)
flash = Flash()

# --- Authentication (py4web Auth) ---
auth = Auth(
    session,
    db,
    define_tables=True,
    use_username=False,  # email-based login
    registration_requires_confirmation=False,
    registration_requires_approval=False,
)

# --- Role-based authorization via Tags (NOT auth_group) ---
# Roles are attached to auth_user records as tags: "admin", "member", "finance".
roles = Tags(db.auth_user, name="role")

ROLES = ("admin", "member", "finance")


def has_role(user_id, role):
    """True if the given user has the given role tag."""
    return bool(user_id) and role in roles.get(user_id)


def grant_role(user_id, role):
    """Attach a role tag to a user (idempotent)."""
    roles.add(user_id, role)
    db.commit()


def revoke_role(user_id, role):
    roles.remove(user_id, role)
    db.commit()


def current_user_roles():
    """Roles for the currently logged-in user (empty list if anonymous)."""
    return roles.get(auth.user_id) if auth.user_id else []


def is_admin():
    return has_role(auth.user_id, "admin")


# --- Global template context (nav flags) ---
class TemplateGlobals(Fixture):
    """Inject auth/nav flags into every rendered template's context."""

    def on_success(self, context):
        context.setdefault("template_inject", {}).update(
            logged_in=auth.is_logged_in,
            is_admin=is_admin(),
        )


navbar = TemplateGlobals()
