"""Add family-selected delivery preferences."""

from alembic import op
import sqlalchemy as sa


revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("adventures") as batch_op:
        batch_op.add_column(
            sa.Column(
                "delivery_target",
                sa.String(length=16),
                server_default=sa.text("'parent'"),
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "delivery_time",
                sa.String(length=5),
                server_default=sa.text("'19:13'"),
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "delivery_timezone",
                sa.String(length=64),
                server_default=sa.text("'Europe/London'"),
                nullable=False,
            )
        )


def downgrade():
    with op.batch_alter_table("adventures") as batch_op:
        batch_op.drop_column("delivery_timezone")
        batch_op.drop_column("delivery_time")
        batch_op.drop_column("delivery_target")
