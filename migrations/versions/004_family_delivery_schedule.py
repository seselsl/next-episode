"""Add family-selected delivery preferences."""

revision = "004"
down_revision = "003"


SQL_UP = """
ALTER TABLE adventures ADD COLUMN IF NOT EXISTS
    delivery_target VARCHAR(16) NOT NULL DEFAULT 'parent';
ALTER TABLE adventures ADD COLUMN IF NOT EXISTS
    delivery_time VARCHAR(5) NOT NULL DEFAULT '19:13';
ALTER TABLE adventures ADD COLUMN IF NOT EXISTS
    delivery_timezone VARCHAR(64) NOT NULL DEFAULT 'Europe/London';
"""

SQL_DOWN = """
ALTER TABLE adventures DROP COLUMN IF EXISTS delivery_timezone;
ALTER TABLE adventures DROP COLUMN IF EXISTS delivery_time;
ALTER TABLE adventures DROP COLUMN IF EXISTS delivery_target;
"""
