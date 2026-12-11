from datetime import datetime, timezone

from sqlalchemy import text

from app.extensions import db


class AdventureStatus:
    ACTIVE = "ACTIVE"
    PAYWALL = "PAYWALL"
    WAITING_EPISODE = "WAITING_EPISODE"
    RELEASING_EPISODE = "RELEASING"
    COMPLETED = "COMPLETED"
    OPTED_OUT = "OPTED_OUT"


class Adventure(db.Model):
    __tablename__ = "adventures"

    id = db.Column(db.Integer, primary_key=True)
    phone_number = db.Column(db.String(32), nullable=False, index=True)
    player_name = db.Column(db.String(80), nullable=True)
    delivery_target = db.Column(db.String(16), nullable=False, default="parent")
    delivery_time = db.Column(db.String(5), nullable=False, default="19:13")
    delivery_timezone = db.Column(
        db.String(64), nullable=False, default="Europe/London"
    )
    parent_phone_number = db.Column(db.String(32), nullable=True)
    dashboard_token_hash = db.Column(db.String(64), unique=True, index=True)
    is_paused = db.Column(db.Boolean, nullable=False, default=False)
    sms_consent = db.Column(db.Boolean, nullable=False, default=False)
    consented_at = db.Column(db.DateTime, nullable=True)
    opted_out_at = db.Column(db.DateTime, nullable=True)
    episode_id = db.Column(db.String(64), nullable=False)
    current_scene_id = db.Column(db.String(64), nullable=True)
    episode_number = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(db.String(32), nullable=False, default=AdventureStatus.ACTIVE)
    mistakes = db.Column(db.Integer, nullable=False, default=0)
    question_attempts = db.Column(db.Integer, nullable=False, default=0)
    hints_used = db.Column(db.Integer, nullable=False, default=0)
    questions_answered = db.Column(db.Integer, nullable=False, default=0)
    current_question_id = db.Column(db.String(64), nullable=True)
    purchased = db.Column(db.Boolean, nullable=False, default=False)
    next_episode_available_at = db.Column(db.DateTime, nullable=True)
    episode_available_at = db.Column(db.DateTime, nullable=True)
    last_episode_sent_at = db.Column(db.DateTime, nullable=True)
    checkout_package = db.Column(db.String(16), nullable=True)
    checkout_session_id = db.Column(db.String(128), nullable=True)
    checkout_url = db.Column(db.Text, nullable=True)
    checkout_started_at = db.Column(db.DateTime, nullable=True)
    next_available_at = db.Column(db.DateTime, nullable=True)
    started_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    completed_at = db.Column(db.DateTime, nullable=True)

    @property
    def billing_phone_number(self):
        """Number allowed to receive payment links and offers, or None if unverified."""
        if self.delivery_target == "child":
            return self.parent_phone_number
        return self.phone_number

    def to_dict(self):
        return {
            "id": self.id,
            "phone_number": self.phone_number,
            "player_name": self.player_name,
            "delivery_target": self.delivery_target,
            "delivery_time": self.delivery_time,
            "delivery_timezone": self.delivery_timezone,
            "sms_consent": self.sms_consent,
            "consented_at": self.consented_at.isoformat() if self.consented_at else None,
            "opted_out_at": self.opted_out_at.isoformat() if self.opted_out_at else None,
            "episode_id": self.episode_id,
            "current_scene_id": self.current_scene_id,
            "episode_number": self.episode_number,
            "status": self.status,
            "mistakes": self.mistakes,
            "question_attempts": self.question_attempts,
            "hints_used": self.hints_used,
            "questions_answered": self.questions_answered,
            "current_question_id": self.current_question_id,
            "purchased": self.purchased,
            "next_episode_available_at": (
                self.next_episode_available_at.isoformat()
                if self.next_episode_available_at
                else None
            ),
            "episode_available_at": (
                self.episode_available_at.isoformat()
                if self.episode_available_at
                else None
            ),
            "last_episode_sent_at": (
                self.last_episode_sent_at.isoformat()
                if self.last_episode_sent_at
                else None
            ),
            "checkout_package": self.checkout_package,
            "checkout_session_id": self.checkout_session_id,
            "checkout_started_at": (
                self.checkout_started_at.isoformat()
                if self.checkout_started_at
                else None
            ),
            "next_available_at": self.next_available_at.isoformat() if self.next_available_at else None,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }


class QuestionUsage(db.Model):
    __tablename__ = "question_usage"

    id = db.Column(db.Integer, primary_key=True)
    phone_number = db.Column(db.String(32), nullable=False, index=True)
    adventure_id = db.Column(db.Integer, db.ForeignKey("adventures.id"), nullable=False)
    question_id = db.Column(db.String(64), nullable=False)
    used_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class SmsDelivery(db.Model):
    __tablename__ = "sms_deliveries"

    id = db.Column(db.Integer, primary_key=True)
    twilio_sid = db.Column(db.String(64), nullable=False, unique=True, index=True)
    phone_number = db.Column(db.String(32), nullable=False)
    status = db.Column(db.String(32), nullable=False)
    error_code = db.Column(db.Integer, nullable=True)
    error_message = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class SmsMessageLog(db.Model):
    __tablename__ = "sms_message_logs"

    id = db.Column(db.Integer, primary_key=True)
    direction = db.Column(db.String(8), nullable=False)
    phone_number = db.Column(db.String(32), nullable=True, index=True)
    twilio_sid = db.Column(db.String(64), nullable=True, index=True)
    status = db.Column(db.String(32), nullable=False)
    body_length = db.Column(db.Integer, nullable=False)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class AdminEvent(db.Model):
    """Append-only record of admin actions; holds no phone numbers or secrets."""

    __tablename__ = "admin_events"

    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(
        db.DateTime, nullable=False, index=True,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )
    action = db.Column(db.String(64), nullable=False)
    # Deliberately not a foreign key so history survives adventure deletion.
    adventure_id = db.Column(db.Integer, nullable=True)
    actor = db.Column(db.String(64), nullable=False)
    details_json = db.Column(db.Text, nullable=False, default="{}")

    __table_args__ = (
        db.Index("ix_admin_events_adventure_timestamp", "adventure_id", "timestamp"),
        db.Index("ix_admin_events_action_timestamp", "action", "timestamp"),
    )


class SmsSuppression(db.Model):
    """Permanent keyed hash of opted-out numbers; kept after data purges."""

    __tablename__ = "sms_suppressions"

    id = db.Column(db.Integer, primary_key=True)
    phone_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class SeasonPurchase(db.Model):
    __tablename__ = "season_purchases"
    __table_args__ = (
        db.UniqueConstraint(
            "phone_number", "world", "season", name="uq_season_purchase"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    phone_number = db.Column(db.String(32), nullable=False, index=True)
    world = db.Column(db.String(64), nullable=False)
    season = db.Column(db.Integer, nullable=False)
    package = db.Column(db.String(16), nullable=False, default="standard")
    amount_pence = db.Column(db.Integer, nullable=False, default=299)
    currency = db.Column(db.String(3), nullable=False, default="gbp")
    stripe_session_id = db.Column(db.String(128), nullable=True, unique=True)
    stripe_payment_id = db.Column(db.String(128), nullable=True, unique=True)
    purchased_at = db.Column(db.DateTime, nullable=True)
    paid_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class EpisodePass(db.Model):
    __tablename__ = "episode_passes"
    __table_args__ = (
        db.Index(
            "uq_active_episode_pass",
            "phone_number",
            "world",
            unique=True,
            sqlite_where=text("replaced_at IS NULL"),
            postgresql_where=text("replaced_at IS NULL"),
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    phone_number = db.Column(db.String(32), nullable=False, index=True)
    world = db.Column(db.String(64), nullable=False)
    season = db.Column(db.Integer, nullable=True)
    product = db.Column(db.String(32), nullable=False)
    remaining = db.Column(db.Integer, nullable=True)
    amount_pence = db.Column(db.Integer, nullable=False)
    stripe_session_id = db.Column(db.String(128), nullable=False, unique=True)
    stripe_payment_id = db.Column(db.String(128), nullable=True, unique=True)
    paid_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    replaced_at = db.Column(db.DateTime, nullable=True)


class EpisodeUnlock(db.Model):
    __tablename__ = "episode_unlocks"
    __table_args__ = (
        db.UniqueConstraint("phone_number", "episode_id", name="uq_phone_episode_unlock"),
    )

    id = db.Column(db.Integer, primary_key=True)
    phone_number = db.Column(db.String(32), nullable=False, index=True)
    episode_id = db.Column(db.String(64), nullable=False)
    episode_pass_id = db.Column(db.Integer, db.ForeignKey("episode_passes.id"), nullable=True)
    unlocked_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class EpisodeCompletion(db.Model):
    __tablename__ = "episode_completions"
    __table_args__ = (
        db.UniqueConstraint(
            "adventure_id", "episode_id", name="uq_adventure_episode_completion"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    adventure_id = db.Column(
        db.Integer, db.ForeignKey("adventures.id"), nullable=False, index=True
    )
    phone_number = db.Column(db.String(32), nullable=False, index=True)
    episode_id = db.Column(db.String(64), nullable=False)
    world = db.Column(db.String(64), nullable=False)
    season = db.Column(db.Integer, nullable=False)
    episode_number = db.Column(db.Integer, nullable=False)
    completed_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
