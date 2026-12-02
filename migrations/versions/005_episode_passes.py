"""Add episode pass purchases and unlock records."""

from alembic import op
import sqlalchemy as sa


revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def _sqlite_table_created(table, columns, indexes):
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        return False
    inspector = sa.inspect(bind)
    if not inspector.has_table(table):
        return False
    actual_columns = {column["name"] for column in inspector.get_columns(table)}
    actual_indexes = {index["name"] for index in inspector.get_indexes(table)}
    if not columns.issubset(actual_columns) or not indexes.issubset(actual_indexes):
        raise RuntimeError(f"Existing {table} table does not match the expected schema")
    return True


def upgrade():
    if not _sqlite_table_created(
        "episode_passes",
        {
            "id", "phone_number", "world", "season", "product", "remaining",
            "amount_pence", "stripe_session_id", "stripe_payment_id", "paid_at",
            "replaced_at",
        },
        {"ix_episode_passes_phone_number", "uq_active_episode_pass"},
    ):
        op.create_table(
            "episode_passes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("phone_number", sa.String(length=32), nullable=False),
            sa.Column("world", sa.String(length=64), nullable=False),
            sa.Column("season", sa.Integer(), nullable=True),
            sa.Column("product", sa.String(length=32), nullable=False),
            sa.Column("remaining", sa.Integer(), nullable=True),
            sa.Column("amount_pence", sa.Integer(), nullable=False),
            sa.Column("stripe_session_id", sa.String(length=128), nullable=False, unique=True),
            sa.Column("stripe_payment_id", sa.String(length=128), nullable=True, unique=True),
            sa.Column("paid_at", sa.DateTime(), nullable=False),
            sa.Column("replaced_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_episode_passes_phone_number", "episode_passes", ["phone_number"])
        op.create_index(
            "uq_active_episode_pass",
            "episode_passes",
            ["phone_number", "world"],
            unique=True,
            sqlite_where=sa.text("replaced_at IS NULL"),
            postgresql_where=sa.text("replaced_at IS NULL"),
        )
    if not _sqlite_table_created(
        "episode_unlocks",
        {"id", "phone_number", "episode_id", "episode_pass_id", "unlocked_at"},
        {"ix_episode_unlocks_phone_number"},
    ):
        op.create_table(
            "episode_unlocks",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("phone_number", sa.String(length=32), nullable=False),
            sa.Column("episode_id", sa.String(length=64), nullable=False),
            sa.Column("episode_pass_id", sa.Integer(), sa.ForeignKey("episode_passes.id"), nullable=False),
            sa.Column("unlocked_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("phone_number", "episode_id", name="uq_phone_episode_unlock"),
        )
        op.create_index("ix_episode_unlocks_phone_number", "episode_unlocks", ["phone_number"])


def downgrade():
    op.drop_index("ix_episode_unlocks_phone_number", table_name="episode_unlocks")
    op.drop_table("episode_unlocks")
    op.drop_index("uq_active_episode_pass", table_name="episode_passes")
    op.drop_index("ix_episode_passes_phone_number", table_name="episode_passes")
    op.drop_table("episode_passes")
