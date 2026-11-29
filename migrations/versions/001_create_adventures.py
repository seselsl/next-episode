"""Create adventures table."""

revision = "001"
down_revision = None


SQL_UP = """
CREATE TABLE IF NOT EXISTS adventures (
    id INTEGER PRIMARY KEY,
    phone_number VARCHAR(32) NOT NULL,
    episode_id VARCHAR(64) NOT NULL,
    current_scene_id VARCHAR(64),
    status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE',
    mistakes INTEGER NOT NULL DEFAULT 0,
    next_available_at DATETIME,
    started_at DATETIME NOT NULL,
    completed_at DATETIME
);
CREATE INDEX IF NOT EXISTS ix_adventures_phone_number
ON adventures (phone_number);
"""

SQL_DOWN = "DROP TABLE IF EXISTS adventures;"
