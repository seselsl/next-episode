from functools import wraps
import hashlib
import hmac
import json
import logging
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, render_template, request
from pydantic import ValidationError
from twilio.base.exceptions import TwilioRestException

from app.admin_schemas import (
    AdventureRecord,
    ParentLinkRequest,
    StoryMessage,
    format_validation_error,
    validate_status_transition,
)
from app.extensions import db, limiter
from app.services.story_service import StoryService
from app.services.phone_service import normalize_phone_number
from app.services.sms_service import SmsConfigurationError, SmsService
from app.models.adventure import (
    AdminEvent,
    Adventure,
    AdventureStatus,
    EpisodeCompletion,
    EpisodePass,
    EpisodeUnlock,
    QuestionUsage,
)
from app.services.payment_service import PASS_NAMES
from app.services.adventure_service import AdventureService
from app.services.retention_service import is_suppressed

admin_bp = Blueprint("admin", __name__)

AUDITED_VALUE_FIELDS = {"status", "episode_id", "episode_number", "sms_consent", "purchased"}


def _log_json(level, event, **fields):
    """Emit one machine-parseable JSON object per line, prefixed with the event name."""
    current_app.logger.log(
        level, "%s %s", event, json.dumps({"event": event, **fields}, default=str, sort_keys=True)
    )


def audit(action, adventure_id=None, **details):
    """Record an admin action in the AdminEvent table and the application log.

    Never include phone numbers or secrets in details. A failure to write the
    event is logged but does not undo the action that has already succeeded.
    """
    actor = hashlib.sha256(
        request.headers.get("X-Admin-Key", "").encode()
    ).hexdigest()[:12]
    _log_json(
        logging.INFO, "admin_audit",
        action=action, adventure_id=adventure_id, actor=actor,
        remote_addr=request.remote_addr, details=details,
    )
    try:
        db.session.add(
            AdminEvent(
                action=action,
                adventure_id=adventure_id,
                actor=actor,
                details_json=json.dumps(details, default=str, sort_keys=True),
            )
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Could not store admin event %s", action)


def _admin_key_matches():
    configured_key = current_app.config.get("ADMIN_API_KEY")
    supplied_key = request.headers.get("X-Admin-Key", "")
    return bool(
        configured_key and supplied_key and hmac.compare_digest(supplied_key, configured_key)
    )


def admin_rate_key():
    # Unauthenticated callers get their own bucket so they cannot exhaust the admin's quota.
    if _admin_key_matches():
        return "admin"
    return f"anonymous:{request.remote_addr}"


DENIED_EVENTS_PER_MINUTE = 30


def record_denied(reason, adventure_id=None):
    """Log a rejected admin request; store it too, capped to avoid table flooding."""
    _log_json(
        logging.WARNING, "admin_denied",
        reason=reason, path=request.path, adventure_id=adventure_id,
        remote_addr=request.remote_addr,
    )
    try:
        since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
        recent = AdminEvent.query.filter(
            AdminEvent.action == "denied", AdminEvent.timestamp >= since
        ).count()
        if recent < DENIED_EVENTS_PER_MINUTE:
            db.session.add(
                AdminEvent(
                    action="denied",
                    adventure_id=adventure_id,
                    actor="unauthenticated",
                    details_json=json.dumps(
                        {"reason": reason, "method": request.method, "path": request.path},
                        sort_keys=True,
                    ),
                )
            )
            db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Could not store denied admin event")


SMS_LIMIT = "10 per minute;100 per hour"


def validate_episode_exists(episode_id):
    """Return an error message unless the episode is a live (non-backup) story."""
    story_service = StoryService()
    try:
        story_service.find_live_episode_file(episode_id)
        story_service.load_episode(episode_id)
    except FileNotFoundError:
        return f"episode_id '{episode_id}' does not exist"
    except ValueError as exc:
        return f"episode_id '{episode_id}' is invalid: {exc}"
    return None


def require_admin_key(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        configured_key = current_app.config.get("ADMIN_API_KEY")
        supplied_key = request.headers.get("X-Admin-Key", "")
        adventure_id = kwargs.get("adventure_id")
        if not configured_key:
            record_denied("admin_key_not_configured", adventure_id)
            return jsonify(error="ADMIN_API_KEY is not configured"), 503
        if not supplied_key or not hmac.compare_digest(supplied_key, configured_key):
            record_denied("invalid_admin_key", adventure_id)
            return jsonify(error="Invalid admin key"), 401
        return view(*args, **kwargs)

    return wrapped


def parse_record_payload(payload, require_required=False):
    if not isinstance(payload, dict):
        return None, "JSON body must be an object"
    if require_required and (
        not str(payload.get("phone_number", "")).strip()
        or not str(payload.get("episode_id", "")).strip()
    ):
        return None, "phone_number and episode_id are required"
    try:
        record = AdventureRecord.model_validate(payload)
    except ValidationError as exc:
        return None, format_validation_error(exc)
    values = record.model_dump(include=record.model_fields_set)
    if "episode_id" in values:
        if values["episode_id"] is None:
            return None, "episode_id cannot be null"
        error = validate_episode_exists(values["episode_id"])
        if error:
            return None, error
    for required in ("phone_number", "status"):
        if required in values and values[required] is None:
            return None, f"{required} cannot be null"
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
                f"{PASS_NAMES.get(episode_pass.product, episode_pass.product)} ({remaining})"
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
@limiter.limit(SMS_LIMIT, key_func=admin_rate_key, scope="admin-sms")
def send_parent_dashboard_link(adventure_id):
    from app.parent import try_send_dashboard_link

    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        return jsonify(error="Adventure not found"), 404
    try:
        data = ParentLinkRequest.model_validate(request.get_json(silent=True) or {})
    except ValidationError:
        return jsonify(error="A valid parent phone number and parent consent are required"), 400
    parent_phone = normalize_phone_number(data.parent_phone_number)
    if data.parent_consent is not True or parent_phone is None:
        return jsonify(error="A valid parent phone number and parent consent are required"), 400
    if adventure.delivery_target == "child" and parent_phone == adventure.phone_number:
        return jsonify(error="Parent phone number must differ from the child's phone"), 400
    if adventure.delivery_target == "parent" and parent_phone != adventure.phone_number:
        return jsonify(error="Parent phone number must match the story phone"), 400
    if adventure.status == AdventureStatus.OPTED_OUT or not adventure.sms_consent:
        return jsonify(error="Adventure requires active SMS consent"), 409
    adventure.parent_phone_number = parent_phone
    status = try_send_dashboard_link(adventure)
    audit("parent_dashboard_link", adventure_id, result=status)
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
    audit("grant_next_episode", adventure_id, episode_id=next_episode["episode_id"])
    return jsonify(
        status="granted" if existing is None else "already_unlocked",
        episode_id=next_episode["episode_id"],
        delivery="awaiting_next",
    ), 200


@admin_bp.post("/api/admin/messages/send")
@require_admin_key
@limiter.limit(SMS_LIMIT, key_func=admin_rate_key, scope="admin-sms")
def send_story_message():
    try:
        payload = StoryMessage.model_validate(request.get_json(silent=True))
    except ValidationError as exc:
        return jsonify(error=format_validation_error(exc)), 400
    payload = payload.model_dump()
    missing = [
        field for field in ("phone_number", "episode_id", "scene_id")
        if not payload[field]
    ]
    if missing:
        return jsonify(error=f"Missing fields: {', '.join(missing)}"), 400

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
    audit(
        "send_story_message", None, episode_id=episode_id,
        scene_id=payload["scene_id"], delivery_status=delivery.status,
    )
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
        values["completed_at"] = AdventureService._utc_now()
    if is_suppressed(values["phone_number"]):
        return jsonify(error="phone_number has opted out of messages"), 409
    adventure = Adventure(**values)
    db.session.add(adventure)
    db.session.commit()
    audit(
        "create_adventure", adventure.id, fields=",".join(sorted(values)),
        status=adventure.status, episode_id=adventure.episode_id,
    )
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
    if "status" in values:
        error = validate_status_transition(adventure.status, values["status"])
        if error:
            return jsonify(error=error), 409
    if values.get("sms_consent") is True and (
        adventure.status == AdventureStatus.OPTED_OUT
        or is_suppressed(values.get("phone_number") or adventure.phone_number)
    ):
        return jsonify(error="An opted-out number cannot be re-consented here"), 409
    changes = {
        field: f"{getattr(adventure, field)}->{value}"
        for field, value in values.items()
        if field in AUDITED_VALUE_FIELDS and getattr(adventure, field) != value
    }
    for field, value in values.items():
        setattr(adventure, field, value)
    db.session.commit()
    audit(
        "update_adventure", adventure_id, fields=",".join(sorted(values)),
        **changes,
    )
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
    audit("delete_adventure", adventure_id)
    return jsonify(status="deleted", adventure_id=adventure_id)
