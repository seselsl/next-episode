"""Add permanent SMS opt-out suppression list."""

from alembic import op
import sqlalchemy as sa


revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "sms_suppressions" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "sms_suppressions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("phone_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_sms_suppressions_phone_hash", "sms_suppressions",
        ["phone_hash"], unique=True,
    )


def downgrade():
    op.drop_index("ix_sms_suppressions_phone_hash", table_name="sms_suppressions")
    op.drop_table("sms_suppressions")
