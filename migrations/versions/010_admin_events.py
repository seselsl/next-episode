"""Add the admin audit event table."""

from alembic import op
import sqlalchemy as sa


revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "admin_events" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "admin_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("timestamp", sa.DateTime(), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("adventure_id", sa.Integer(), nullable=True),
        sa.Column("actor", sa.String(64), nullable=False),
        sa.Column("details_json", sa.Text(), nullable=False),
    )
    op.create_index("ix_admin_events_timestamp", "admin_events", ["timestamp"])
    op.create_index(
        "ix_admin_events_adventure_timestamp", "admin_events", ["adventure_id", "timestamp"]
    )
    op.create_index("ix_admin_events_action_timestamp", "admin_events", ["action", "timestamp"])


def downgrade():
    op.drop_index("ix_admin_events_action_timestamp", table_name="admin_events")
    op.drop_index("ix_admin_events_adventure_timestamp", table_name="admin_events")
    op.drop_index("ix_admin_events_timestamp", table_name="admin_events")
    op.drop_table("admin_events")
