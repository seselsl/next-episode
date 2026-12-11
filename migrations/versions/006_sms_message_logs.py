"""Add inbound and outbound SMS metadata history."""

from alembic import op
import sqlalchemy as sa


revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if bind.dialect.name == "sqlite" and inspector.has_table("sms_message_logs"):
        columns = {column["name"] for column in inspector.get_columns("sms_message_logs")}
        indexes = {index["name"] for index in inspector.get_indexes("sms_message_logs")}
        if not {
            "id", "direction", "phone_number", "twilio_sid", "status",
            "body_length", "created_at", "updated_at",
        }.issubset(columns) or not {
            "ix_sms_message_logs_phone_number", "ix_sms_message_logs_twilio_sid",
        }.issubset(indexes):
            raise RuntimeError("Existing sms_message_logs table does not match the expected schema")
        return
    op.create_table(
        "sms_message_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("phone_number", sa.String(length=32), nullable=True),
        sa.Column("twilio_sid", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("body_length", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_sms_message_logs_phone_number", "sms_message_logs", ["phone_number"])
    op.create_index("ix_sms_message_logs_twilio_sid", "sms_message_logs", ["twilio_sid"])


def downgrade():
    op.drop_index("ix_sms_message_logs_twilio_sid", table_name="sms_message_logs")
    op.drop_index("ix_sms_message_logs_phone_number", table_name="sms_message_logs")
    op.drop_table("sms_message_logs")
