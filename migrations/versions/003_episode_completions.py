"""Track individual episode completions for analytics."""

from alembic import op
import sqlalchemy as sa


revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "episode_completions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("adventure_id", sa.Integer(), nullable=False),
        sa.Column("phone_number", sa.String(length=32), nullable=False),
        sa.Column("episode_id", sa.String(length=64), nullable=False),
        sa.Column("world", sa.String(length=64), nullable=False),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("episode_number", sa.Integer(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["adventure_id"], ["adventures.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "adventure_id",
            "episode_id",
            name="uq_adventure_episode_completion",
        ),
    )
    op.create_index(
        "ix_episode_completions_adventure_id",
        "episode_completions",
        ["adventure_id"],
        unique=False,
    )
    op.create_index(
        "ix_episode_completions_phone_number",
        "episode_completions",
        ["phone_number"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        "ix_episode_completions_phone_number", table_name="episode_completions"
    )
    op.drop_index(
        "ix_episode_completions_adventure_id", table_name="episode_completions"
    )
    op.drop_table("episode_completions")
