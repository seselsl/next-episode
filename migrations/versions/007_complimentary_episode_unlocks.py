"""Allow episode unlocks granted without a paid pass."""

from alembic import op
import sqlalchemy as sa


revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def _pass_id_nullable():
    columns = sa.inspect(op.get_bind()).get_columns("episode_unlocks")
    return next(column["nullable"] for column in columns if column["name"] == "episode_pass_id")


def upgrade():
    if not _pass_id_nullable():
        with op.batch_alter_table("episode_unlocks") as batch:
            batch.alter_column(
                "episode_pass_id", existing_type=sa.Integer(), nullable=True
            )


def downgrade():
    bind = op.get_bind()
    if bind.execute(
        sa.text("SELECT COUNT(*) FROM episode_unlocks WHERE episode_pass_id IS NULL")
    ).scalar():
        raise RuntimeError(
            "Cannot downgrade while complimentary episode unlocks exist"
        )
    if _pass_id_nullable():
        with op.batch_alter_table("episode_unlocks") as batch:
            batch.alter_column(
                "episode_pass_id", existing_type=sa.Integer(), nullable=False
            )
