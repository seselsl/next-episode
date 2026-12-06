from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate

db = SQLAlchemy()
migrate = Migrate()
# Counters are kept per worker process unless RATELIMIT_STORAGE_URI points at
# shared storage such as Redis.
limiter = Limiter(key_func=get_remote_address, default_limits=[])
