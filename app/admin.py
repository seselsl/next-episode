from datetime import datetime
from functools import wraps
import hmac

from flask import Blueprint, current_app, jsonify, render_template, request
from twilio.base.exceptions import TwilioRestException

from app.extensions import db
from app.services.story_service import StoryService
from app.services.phone_service import normalize_phone_number
from app.services.sms_service import SmsConfigurationError, SmsService
from app.models.adventure import (
    Adventure,
    AdventureStatus,
    EpisodeCompletion,
    EpisodePass,
    EpisodeUnlock,
    QuestionUsage,
)
from app.services.payment_service import PASS_NAMES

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
    passes = {}
    for episode_pass in EpisodePass.query.filter_by(replaced_at=None).all():
        passes[(episode_pass.phone_number, episode_pass.world)] = episode_pass
    story_service = StoryService()
    adventure_passes = {}
    for adventure in rows:
        episode = story_service.load_episode(adventure.episode_id)
        episode_pass = passes.get(
            (adventure.phone_number, episode.get("world"))
        )
        if (
            episode_pass
            and episode_pass.product == "PASS_FULL_SEASON"
            and episode_pass.season != episode.get("season")
        ):
            episode_pass = None
        if episode_pass is None:
            adventure_passes[adventure.id] = "free"
        else:
            remaining = (
                "unlimited"
                if episode_pass.remaining is None
                else f"{episode_pass.remaining} episodes left"
            )
            adventure_passes[adventure.id] = (
                f"{PASS_NAMES[episode_pass.product]} ({remaining})"
            )
    return render_template(
        "admin/adventures.html",
        adventures=rows,
        adventure_packages=adventure_passes,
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


@admin_bp.post("/api/admin/adventures/<int:adventure_id>/parent-dashboard-link")
@require_admin_key
def send_parent_dashboard_link(adventure_id):
    from app.parent import try_send_dashboard_link

    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        return jsonify(error="Adventure not found"), 404
    data = request.get_json(silent=True) or {}
    parent_phone = normalize_phone_number(data.get("parent_phone_number"))
    if data.get("parent_consent") is not True or parent_phone is None:
        return jsonify(error="A valid parent phone number and parent consent are required"), 400
    if adventure.delivery_target == "child" and parent_phone == adventure.phone_number:
        return jsonify(error="Parent phone number must differ from the child's phone"), 400
    if adventure.delivery_target == "parent" and parent_phone != adventure.phone_number:
        return jsonify(error="Parent phone number must match the story phone"), 400
    if adventure.status == AdventureStatus.OPTED_OUT or not adventure.sms_consent:
        return jsonify(error="Adventure requires active SMS consent"), 409
    adventure.parent_phone_number = parent_phone
    status = try_send_dashboard_link(adventure)
    if status == "failed":
        return jsonify(error="Could not send parent dashboard link; check server logs"), 503
    return jsonify(status=status), 200


@admin_bp.post("/api/admin/adventures/<int:adventure_id>/grant-next-episode")
@require_admin_key
def grant_next_episode(adventure_id):
    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        return jsonify(error="Adventure not found"), 404
    if adventure.status not in {AdventureStatus.PAYWALL, AdventureStatus.WAITING_EPISODE}:
        return jsonify(error="Adventure must be at the paywall"), 409
    if not adventure.sms_consent:
        return jsonify(error="Adventure requires SMS consent"), 409

    next_episode = StoryService().get_next_episode(adventure.episode_id)
    if next_episode is None:
        return jsonify(error="No next episode is available"), 409
    existing = EpisodeUnlock.query.filter_by(
        phone_number=adventure.phone_number,
        episode_id=next_episode["episode_id"],
    ).first()
    if adventure.status == AdventureStatus.WAITING_EPISODE:
        if adventure.next_episode_available_at is None and existing is not None:
            return jsonify(
                status=(
                    "already_granted"
                    if existing.episode_pass_id is None
                    else "already_unlocked"
                ),
                episode_id=next_episode["episode_id"],
                delivery="awaiting_next",
            ), 200
        return jsonify(error="Adventure must be at the paywall"), 409

    claimed = Adventure.query.filter_by(
        id=adventure_id, status=AdventureStatus.PAYWALL
    ).update({
        "status": AdventureStatus.WAITING_EPISODE,
        "next_episode_available_at": None,
    })
    if claimed != 1:
        db.session.rollback()
        return jsonify(error="Adventure status changed; retry the request"), 409
    if existing is None:
        db.session.add(
            EpisodeUnlock(
                phone_number=adventure.phone_number,
                episode_id=next_episode["episode_id"],
                episode_pass_id=None,
            )
        )
    db.session.commit()
    current_app.logger.info(
        "Complimentary next episode granted (adventure_id=%s, episode_id=%s)",
        adventure_id,
        next_episode["episode_id"],
    )
    return jsonify(
        status="granted" if existing is None else "already_unlocked",
        episode_id=next_episode["episode_id"],
        delivery="awaiting_next",
    ), 200


@admin_bp.post("/api/admin/messages/send")
@require_admin_key
def send_story_message():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="JSON body must be an object"), 400
    required = ("phone_number", "episode_id", "scene_id")
    missing = [field for field in required if not payload.get(field)]
    if missing:
        return jsonify(error=f"Missing fields: {', '.join(missing)}"), 400
    unknown = set(payload) - {
        "phone_number",
        "episode_id",
        "scene_id",
        "player_name",
        "question_id",
    }
    if unknown:
        return jsonify(error=f"Unknown fields: {', '.join(sorted(unknown))}"), 400

    phone_number = normalize_phone_number(payload["phone_number"])
    if phone_number is None:
        return jsonify(
            error="phone_number must include a valid international country code"
        ), 400
    player_name = str(payload.get("player_name") or "").strip() or None
    if player_name and len(player_name) > 80:
        return jsonify(error="player_name must be 80 characters or fewer"), 400

    episode_id = str(payload["episode_id"]).strip()
    story_service = StoryService()
    try:
        scene = story_service.get_scene(
            episode_id,
            str(payload["scene_id"]).strip(),
        )
        question = None
        if not scene.get("reveal"):
            question_service = story_service.question_service_for_episode(
                episode_id
            )
            requested_question_id = str(
                payload.get("question_id") or ""
            ).strip()
            if (
                requested_question_id
                and scene.get("question_id")
                and requested_question_id != scene["question_id"]
            ):
                return jsonify(
                    error=(
                        "question_id must match the question configured "
                        "for this scene"
                    )
                ), 400
            selected_question_id = (
                requested_question_id or scene.get("question_id")
            )
            if selected_question_id:
                question = question_service.load_question(
                    selected_question_id
                )
            else:
                question = question_service.select_question(
                    scene["question_type"],
                    scene["difficulty"],
                )
        elif payload.get("question_id"):
            return jsonify(error="Reveal scenes do not have questions"), 400
    except (FileNotFoundError, KeyError, LookupError) as exc:
        return jsonify(error=str(exc)), 404

    personalized_scene = dict(scene)
    if player_name is not None:
        personalized_scene["message"] = scene["message"].replace(
            "[YOUR NAME]", player_name
        )
    message = SmsService.format_scene(personalized_scene, question)
    try:
        delivery = SmsService().send_scene(phone_number, personalized_scene, question)
    except SmsConfigurationError as exc:
        return jsonify(error=str(exc), message=message), 503
    except TwilioRestException as exc:
        current_app.logger.error(
            "Admin story message rejected by Twilio for destination %s "
            "(code=%s, status=%s, message=%s)",
            SmsService.destination_hint(phone_number),
            exc.code,
            exc.status,
            exc.msg,
        )
        return jsonify(
            error="Twilio rejected the story message",
            twilio_code=exc.code,
        ), 502

    db.session.commit()
    result = dict(
        status="sent",
        phone_number=phone_number,
        episode_id=episode_id,
        scene_id=payload["scene_id"],
        question_id=question["question_id"] if question else None,
        message=message,
        delivery_sid=delivery.sid,
        delivery_status=delivery.status,
    )
    if "sms_split_before" in personalized_scene:
        result["message_parts"] = SmsService.format_scene_messages(personalized_scene)
    return jsonify(result), 201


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
