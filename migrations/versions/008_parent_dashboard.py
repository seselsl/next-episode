"""Add parent dashboard access and pause state."""

from alembic import op
import sqlalchemy as sa


revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("adventures")}
    with op.batch_alter_table("adventures") as batch:
        if "parent_phone_number" not in columns:
            batch.add_column(sa.Column("parent_phone_number", sa.String(32)))
        if "dashboard_token_hash" not in columns:
            batch.add_column(sa.Column("dashboard_token_hash", sa.String(64)))
        if "is_paused" not in columns:
            batch.add_column(sa.Column(
                "is_paused", sa.Boolean(), nullable=False,
                server_default=sa.false(),
            ))
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("adventures")}
    if "ix_adventures_dashboard_token_hash" not in indexes:
        op.create_index(
            "ix_adventures_dashboard_token_hash", "adventures",
            ["dashboard_token_hash"], unique=True,
        )


def downgrade():
    op.drop_index("ix_adventures_dashboard_token_hash", table_name="adventures")
    with op.batch_alter_table("adventures") as batch:
        batch.drop_column("is_paused")
        batch.drop_column("dashboard_token_hash")
        batch.drop_column("parent_phone_number")
