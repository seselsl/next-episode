from datetime import datetime, timezone

from app.extensions import db


class AdventureStatus:
    ACTIVE = "ACTIVE"
    PENALTY = "PENALTY"
    PAYWALL = "PAYWALL"
    COMPLETED = "COMPLETED"


class Adventure(db.Model):
    __tablename__ = "adventures"

    id = db.Column(db.Integer, primary_key=True)
    phone_number = db.Column(db.String(32), nullable=False, index=True)
    episode_id = db.Column(db.String(64), nullable=False)
    current_scene_id = db.Column(db.String(64), nullable=True)
    status = db.Column(db.String(16), nullable=False, default=AdventureStatus.ACTIVE)
    mistakes = db.Column(db.Integer, nullable=False, default=0)
    next_available_at = db.Column(db.DateTime, nullable=True)
    started_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    completed_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "phone_number": self.phone_number,
            "episode_id": self.episode_id,
            "current_scene_id": self.current_scene_id,
            "status": self.status,
            "mistakes": self.mistakes,
            "next_available_at": self.next_available_at.isoformat() if self.next_available_at else None,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }
