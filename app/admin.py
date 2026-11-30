from datetime import datetime
from functools import wraps
import hmac

from flask import Blueprint, current_app, jsonify, render_template, request

from app.extensions import db
from app.services.story_service import StoryService
from app.models.adventure import (
    Adventure,
    AdventureStatus,
    EpisodeCompletion,
    QuestionUsage,
    SeasonPurchase,
)

admin_bp = Blueprint("admin", __name__)

ALLOWED_STATUS_VALUES = {
    AdventureStatus.ACTIVE,
    AdventureStatus.PAYWALL,
    AdventureStatus.WAITING_EPISODE,
    AdventureStatus.RELEASING_EPISODE,
    AdventureStatus.COMPLETED,
    AdventureStatus.OPTED_OUT,
}
EDITABLE_FIELDS = {
    "phone_number",
    "player_name",
    "delivery_target",
    "delivery_time",
    "delivery_timezone",
    "sms_consent",
    "episode_id",
    "episode_number",
    "current_scene_id",
    "status",
    "mistakes",
    "question_attempts",
    "hints_used",
    "questions_answered",
    "current_question_id",
    "purchased",
    "next_available_at",
    "next_episode_available_at",
    "episode_available_at",
    "last_episode_sent_at",
    "consented_at",
    "opted_out_at",
    "completed_at",
}
DATETIME_FIELDS = {
    "next_available_at",
    "next_episode_available_at",
    "episode_available_at",
    "last_episode_sent_at",
    "consented_at",
    "opted_out_at",
    "completed_at",
}
INTEGER_FIELDS = {
    "mistakes",
    "question_attempts",
    "hints_used",
    "questions_answered",
    "episode_number",
}
BOOLEAN_FIELDS = {"sms_consent", "purchased"}


def require_admin_key(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        configured_key = current_app.config.get("ADMIN_API_KEY")
        supplied_key = request.headers.get("X-Admin-Key", "")
        if not configured_key:
            return jsonify(error="ADMIN_API_KEY is not configured"), 503
        if not supplied_key or not hmac.compare_digest(supplied_key, configured_key):
            return jsonify(error="Invalid admin key"), 401
        return view(*args, **kwargs)

    return wrapped


def parse_record_payload(payload, require_required=False):
    if not isinstance(payload, dict):
        return None, "JSON body must be an object"
    unknown = set(payload) - EDITABLE_FIELDS
    if unknown:
        return None, f"Unknown fields: {', '.join(sorted(unknown))}"
    if require_required and (
        not str(payload.get("phone_number", "")).strip()
        or not str(payload.get("episode_id", "")).strip()
    ):
        return None, "phone_number and episode_id are required"

    values = {}
    for field, value in payload.items():
        if field in INTEGER_FIELDS:
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                return None, f"{field} must be a non-negative integer"
        elif field in BOOLEAN_FIELDS and not isinstance(value, bool):
            return None, f"{field} must be a boolean"
        elif field == "status" and value not in ALLOWED_STATUS_VALUES:
            return None, f"status must be one of {sorted(ALLOWED_STATUS_VALUES)}"
        elif field in DATETIME_FIELDS:
            if value is not None:
                try:
                    value = datetime.fromisoformat(value.replace("Z", "+00:00"))
                except (AttributeError, TypeError, ValueError):
                    return None, f"{field} must be an ISO-8601 datetime or null"
        values[field] = value
    return values, None


@admin_bp.get("/admin/adventures")
def adventures():
    rows = Adventure.query.order_by(Adventure.started_at.desc()).all()
    purchases = {
        (purchase.phone_number, purchase.world, purchase.season): purchase
        for purchase in SeasonPurchase.query.all()
    }
    story_service = StoryService()
    adventure_packages = {}
    for adventure in rows:
        episode = story_service.load_episode(adventure.episode_id)
        purchase = purchases.get((
            adventure.phone_number,
            episode.get("world"),
            episode.get("season"),
        ))
        adventure_packages[adventure.id] = purchase.package if purchase else "free"
    return render_template(
        "admin/adventures.html",
        adventures=rows,
        adventure_packages=adventure_packages,
    )


@admin_bp.get("/api/admin/adventures")
@require_admin_key
def list_adventures_api():
    return jsonify(
        adventures=[
            adventure.to_dict()
            for adventure in Adventure.query.order_by(
                Adventure.started_at.desc()
            ).all()
        ]
    )


@admin_bp.post("/api/admin/adventures")
@require_admin_key
def create_adventure_record():
    values, error = parse_record_payload(request.get_json(silent=True), True)
    if error:
        return jsonify(error=error), 400
    values.setdefault("status", AdventureStatus.ACTIVE)
    if values["status"] == AdventureStatus.COMPLETED and not values.get(
        "completed_at"
    ):
        values["completed_at"] = datetime.utcnow()
    adventure = Adventure(**values)
    db.session.add(adventure)
    db.session.commit()
    return jsonify(adventure.to_dict()), 201


@admin_bp.patch("/api/admin/adventures/<int:adventure_id>")
@require_admin_key
def update_adventure_record(adventure_id):
    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        return jsonify(error="Adventure not found"), 404
    values, error = parse_record_payload(request.get_json(silent=True))
    if error:
        return jsonify(error=error), 400
    for field, value in values.items():
        setattr(adventure, field, value)
    db.session.commit()
    return jsonify(adventure.to_dict())


@admin_bp.delete("/api/admin/adventures/<int:adventure_id>")
@require_admin_key
def delete_adventure_record(adventure_id):
    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        return jsonify(error="Adventure not found"), 404
    QuestionUsage.query.filter_by(adventure_id=adventure_id).delete()
    EpisodeCompletion.query.filter_by(adventure_id=adventure_id).delete()
    db.session.delete(adventure)
    db.session.commit()
    return jsonify(status="deleted", adventure_id=adventure_id)
