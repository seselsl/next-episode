"""Track individual episode completions for analytics."""

revision = "003"
down_revision = "002"


SQL_UP = """
CREATE TABLE IF NOT EXISTS episode_completions (
    id SERIAL PRIMARY KEY,
    adventure_id INTEGER NOT NULL REFERENCES adventures(id),
    phone_number VARCHAR(32) NOT NULL,
    episode_id VARCHAR(64) NOT NULL,
    world VARCHAR(64) NOT NULL,
    season INTEGER NOT NULL,
    episode_number INTEGER NOT NULL,
    completed_at TIMESTAMP NOT NULL,
    UNIQUE (adventure_id, episode_id)
);
CREATE INDEX IF NOT EXISTS ix_episode_completions_adventure_id
ON episode_completions (adventure_id);
CREATE INDEX IF NOT EXISTS ix_episode_completions_phone_number
ON episode_completions (phone_number);
"""

SQL_DOWN = "DROP TABLE IF EXISTS episode_completions;"
