"""Add season package and episode release fields."""

revision = "002"
down_revision = "001"


SQL_UP = """
ALTER TABLE adventures ADD COLUMN IF NOT EXISTS
    episode_number INTEGER NOT NULL DEFAULT 1;
ALTER TABLE adventures ADD COLUMN IF NOT EXISTS next_episode_available_at TIMESTAMP;
ALTER TABLE adventures ADD COLUMN IF NOT EXISTS episode_available_at TIMESTAMP;
ALTER TABLE adventures ADD COLUMN IF NOT EXISTS last_episode_sent_at TIMESTAMP;
ALTER TABLE adventures ADD COLUMN IF NOT EXISTS checkout_package VARCHAR(16);
ALTER TABLE adventures ADD COLUMN IF NOT EXISTS checkout_session_id VARCHAR(128);
ALTER TABLE adventures ADD COLUMN IF NOT EXISTS checkout_url TEXT;
ALTER TABLE adventures ADD COLUMN IF NOT EXISTS checkout_started_at TIMESTAMP;
ALTER TABLE adventures ALTER COLUMN status TYPE VARCHAR(32);

CREATE TABLE IF NOT EXISTS season_purchases (
    id SERIAL PRIMARY KEY,
    phone_number VARCHAR(32) NOT NULL,
    world VARCHAR(64) NOT NULL,
    season INTEGER NOT NULL,
    package VARCHAR(16) NOT NULL DEFAULT 'standard',
    amount_pence INTEGER NOT NULL DEFAULT 199,
    currency VARCHAR(3) NOT NULL DEFAULT 'gbp',
    stripe_session_id VARCHAR(128) UNIQUE,
    stripe_payment_id VARCHAR(128) UNIQUE,
    purchased_at TIMESTAMP,
    paid_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (phone_number, world, season)
);
ALTER TABLE season_purchases ADD COLUMN IF NOT EXISTS
    package VARCHAR(16) NOT NULL DEFAULT 'standard';
ALTER TABLE season_purchases ADD COLUMN IF NOT EXISTS
    amount_pence INTEGER NOT NULL DEFAULT 199;
ALTER TABLE season_purchases ADD COLUMN IF NOT EXISTS
    currency VARCHAR(3) NOT NULL DEFAULT 'gbp';
ALTER TABLE season_purchases ADD COLUMN IF NOT EXISTS
    stripe_payment_id VARCHAR(128);
ALTER TABLE season_purchases ADD COLUMN IF NOT EXISTS purchased_at TIMESTAMP;
ALTER TABLE season_purchases ADD COLUMN IF NOT EXISTS paid_at TIMESTAMP;
UPDATE season_purchases SET purchased_at = paid_at WHERE purchased_at IS NULL;
UPDATE season_purchases SET paid_at = purchased_at WHERE paid_at IS NULL;
UPDATE season_purchases SET paid_at = CURRENT_TIMESTAMP WHERE paid_at IS NULL;
ALTER TABLE season_purchases ALTER COLUMN paid_at SET NOT NULL;
ALTER TABLE season_purchases ALTER COLUMN paid_at SET DEFAULT CURRENT_TIMESTAMP;
CREATE INDEX IF NOT EXISTS ix_season_purchases_phone_number
ON season_purchases (phone_number);
"""

SQL_DOWN = """
DROP TABLE IF EXISTS season_purchases;
ALTER TABLE adventures DROP COLUMN IF EXISTS last_episode_sent_at;
ALTER TABLE adventures DROP COLUMN IF EXISTS checkout_started_at;
ALTER TABLE adventures DROP COLUMN IF EXISTS checkout_url;
ALTER TABLE adventures DROP COLUMN IF EXISTS checkout_session_id;
ALTER TABLE adventures DROP COLUMN IF EXISTS checkout_package;
ALTER TABLE adventures ALTER COLUMN status TYPE VARCHAR(16);
ALTER TABLE adventures DROP COLUMN IF EXISTS episode_available_at;
ALTER TABLE adventures DROP COLUMN IF EXISTS next_episode_available_at;
ALTER TABLE adventures DROP COLUMN IF EXISTS episode_number;
"""
