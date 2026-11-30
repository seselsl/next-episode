"""Add traveller package, question, consent, and episode release fields."""

from alembic import op
import sqlalchemy as sa


revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("adventures") as batch_op:
        batch_op.add_column(
            sa.Column("player_name", sa.String(length=80), nullable=True)
        )
        batch_op.add_column(
            sa.Column("sms_consent", sa.Boolean(), server_default="0", nullable=False)
        )
        batch_op.add_column(sa.Column("consented_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("opted_out_at", sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column("episode_number", sa.Integer(), server_default="1", nullable=False)
        )
        batch_op.add_column(
            sa.Column(
                "question_attempts", sa.Integer(), server_default="0", nullable=False
            )
        )
        batch_op.add_column(
            sa.Column("hints_used", sa.Integer(), server_default="0", nullable=False)
        )
        batch_op.add_column(
            sa.Column(
                "questions_answered", sa.Integer(), server_default="0", nullable=False
            )
        )
        batch_op.add_column(
            sa.Column("current_question_id", sa.String(length=64), nullable=True)
        )
        batch_op.add_column(
            sa.Column("purchased", sa.Boolean(), server_default="0", nullable=False)
        )
        batch_op.add_column(
            sa.Column("next_episode_available_at", sa.DateTime(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("episode_available_at", sa.DateTime(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("last_episode_sent_at", sa.DateTime(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("checkout_package", sa.String(length=16), nullable=True)
        )
        batch_op.add_column(
            sa.Column("checkout_session_id", sa.String(length=128), nullable=True)
        )
        batch_op.add_column(sa.Column("checkout_url", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("checkout_started_at", sa.DateTime(), nullable=True)
        )
        batch_op.alter_column(
            "status",
            existing_type=sa.String(length=16),
            type_=sa.String(length=32),
            existing_nullable=False,
        )

    op.create_table(
        "season_purchases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("phone_number", sa.String(length=32), nullable=False),
        sa.Column("world", sa.String(length=64), nullable=False),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column(
            "package",
            sa.String(length=16),
            server_default=sa.text("'standard'"),
            nullable=False,
        ),
        sa.Column(
            "amount_pence", sa.Integer(), server_default="299", nullable=False
        ),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=sa.text("'gbp'"),
            nullable=False,
        ),
        sa.Column("stripe_session_id", sa.String(length=128), nullable=True),
        sa.Column("stripe_payment_id", sa.String(length=128), nullable=True),
        sa.Column("purchased_at", sa.DateTime(), nullable=True),
        sa.Column(
            "paid_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("phone_number", "world", "season", name="uq_season_purchase"),
        sa.UniqueConstraint("stripe_payment_id"),
        sa.UniqueConstraint("stripe_session_id"),
    )
    op.create_index(
        "ix_season_purchases_phone_number",
        "season_purchases",
        ["phone_number"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        "ix_season_purchases_phone_number", table_name="season_purchases"
    )
    op.drop_table("season_purchases")
    with op.batch_alter_table("adventures") as batch_op:
        batch_op.alter_column(
            "status",
            existing_type=sa.String(length=32),
            type_=sa.String(length=16),
            existing_nullable=False,
        )
        for column in (
            "checkout_started_at",
            "checkout_url",
            "checkout_session_id",
            "checkout_package",
            "last_episode_sent_at",
            "episode_available_at",
            "next_episode_available_at",
            "purchased",
            "current_question_id",
            "questions_answered",
            "hints_used",
            "question_attempts",
            "episode_number",
            "opted_out_at",
            "consented_at",
            "sms_consent",
            "player_name",
        ):
            batch_op.drop_column(column)
