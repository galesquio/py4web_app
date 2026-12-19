from py4web import DAL, Session, Cache, Flash

from . import settings

# Database
db = DAL(
    settings.DB_URI,
    folder=settings.DB_FOLDER,
    pool_size=settings.DB_POOL_SIZE,
    migrate=True,
)

# Session (signed/encrypted cookie)
session = Session(secret=settings.SESSION_SECRET_KEY)

# Cache (in-memory LRU)
cache = Cache(size=1000)

# Flash messages
flash = Flash()
