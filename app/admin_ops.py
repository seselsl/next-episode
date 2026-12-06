"""Admin operations for supporting individual SMS adventures."""

from collections import defaultdict
import json

from flask import Blueprint, current_app, jsonify, request
from pydantic import ValidationError
from sqlalchemy import func
from twilio.base.exceptions import TwilioRestException

from app.admin import SMS_LIMIT, admin_rate_key, audit, require_admin_key, validate_episode_exists
from app.admin_schemas import RepairRequest, UnlockEpisodeRequest, format_validation_error
from app.extensions import db, limiter
from app.models.adventure import (
    AdminEvent,
    Adventure,
    AdventureStatus,
    EpisodeCompletion,
    EpisodePass,
    EpisodeUnlock,
    QuestionUsage,
    SmsMessageLog,
)
from app.services.adventure_service import AdventureService
from app.services.question_service import QuestionService
from app.services.retention_service import is_suppressed
from app.services.sms_service import SmsConfigurationError, SmsService
from app.services.story_service import StoryService

admin_ops_bp = Blueprint("admin_ops", __name__)
STUCK_RELEASE_MINUTES = 15
OVERDUE_RELEASE_MINUTES = 60


def _iso(value):
    return value.replace(tzinfo=None).isoformat() if value else None


def _get_adventure(adventure_id):
    return db.session.get(Adventure, adventure_id)


@admin_ops_bp.get("/api/admin/adventures/<int:adventure_id>/timeline")
@require_admin_key
def adventure_timeline(adventure_id):
    adventure = _get_adventure(adventure_id)
    if adventure is None:
        return jsonify(error="Adventure not found"), 404
    try:
        limit = min(max(int(request.args.get("limit", 100)), 1), 500)
    except ValueError:
        return jsonify(error="limit must be an integer"), 400

    phones = {adventure.phone_number}
    if adventure.parent_phone_number:
        phones.add(adventure.parent_phone_number)
    events = []

    def add(at, kind, **details):
        if at is not None:
            events.append({"at": _iso(at), "type": kind, **details})

    add(adventure.started_at, "adventure_started", episode_id=adventure.episode_id)
    add(adventure.consented_at, "sms_consent_given")
    add(adventure.opted_out_at, "opted_out")
    add(adventure.completed_at, "adventure_completed")
    for row in EpisodeCompletion.query.filter_by(adventure_id=adventure_id):
        add(row.completed_at, "episode_completed", episode_id=row.episode_id)
    for row in EpisodeUnlock.query.filter_by(phone_number=adventure.phone_number):
        add(
            row.unlocked_at, "episode_unlocked", episode_id=row.episode_id,
            complimentary=row.episode_pass_id is None,
        )
    for row in EpisodePass.query.filter_by(phone_number=adventure.phone_number):
        add(
            row.paid_at, "pass_granted", product=row.product, world=row.world,
            amount_pence=row.amount_pence, remaining=row.remaining,
            replaced=row.replaced_at is not None,
        )
    for row in SmsMessageLog.query.filter(SmsMessageLog.phone_number.in_(phones)):
        add(
            row.created_at, "sms_" + row.direction, status=row.status,
            body_length=row.body_length,
            to_parent=row.phone_number == adventure.parent_phone_number
            and row.phone_number != adventure.phone_number,
        )
    for row in AdminEvent.query.filter_by(adventure_id=adventure_id):
        try:
            details = json.loads(row.details_json)
        except ValueError:
            details = {}
        add(row.timestamp, "admin_" + row.action, actor=row.actor, details=details)
    events.sort(key=lambda event: event["at"], reverse=True)
    return jsonify(
        adventure_id=adventure_id, status=adventure.status,
        episode_id=adventure.episode_id, scene_id=adventure.current_scene_id,
        events=events[:limit], truncated=len(events) > limit,
    )


@admin_ops_bp.get("/api/admin/adventures/<int:adventure_id>/events")
@require_admin_key
def adventure_admin_events(adventure_id):
    try:
        limit = min(max(int(request.args.get("limit", 100)), 1), 500)
    except ValueError:
        return jsonify(error="limit must be an integer"), 400
    rows = (
        AdminEvent.query.filter_by(adventure_id=adventure_id)
        .order_by(AdminEvent.timestamp.desc(), AdminEvent.id.desc())
        .limit(limit)
        .all()
    )
    events = []
    for row in rows:
        try:
            details = json.loads(row.details_json)
        except (TypeError, ValueError):
            details = {}
        events.append(
            {
                "id": row.id,
                "timestamp": _iso(row.timestamp),
                "action": row.action,
                "actor": row.actor,
                "details": details,
            }
        )
    return jsonify(adventure_id=adventure_id, events=events)


@admin_ops_bp.post("/api/admin/adventures/<int:adventure_id>/resend-current-scene")
@require_admin_key
@limiter.limit(SMS_LIMIT, key_func=admin_rate_key, scope="admin-sms")
def resend_current_scene(adventure_id):
    adventure = _get_adventure(adventure_id)
    if adventure is None:
        return jsonify(error="Adventure not found"), 404
    if adventure.status != AdventureStatus.ACTIVE or not adventure.sms_consent:
        return jsonify(error="Adventure must be active with SMS consent"), 409
    service = AdventureService()
    try:
        scene = service.story_service.get_scene(
            adventure.episode_id, adventure.current_scene_id
        )
        question = None if scene.get("reveal") else service.load_current_question(adventure)
    except (FileNotFoundError, KeyError, LookupError):
        return jsonify(error="Current scene or question could not be loaded; see /health"), 409
    if not scene.get("reveal") and question is None:
        return jsonify(error="No current question is recorded; see /health"), 409
    try:
        delivery = SmsService().send_scene(
            adventure.phone_number,
            service.personalize_scene(scene, adventure.player_name),
            question,
        )
    except SmsConfigurationError as exc:
        return jsonify(error=str(exc)), 503
    except TwilioRestException as exc:
        current_app.logger.error(
            "Resend rejected by Twilio (adventure_id=%s, code=%s)", adventure_id, exc.code
        )
        return jsonify(error="Twilio rejected the message", twilio_code=exc.code), 502
    if delivery is None:
        return jsonify(error="Destination has opted out of messages"), 409
    db.session.commit()
    audit("resend_current_scene", adventure_id, scene_id=scene["scene_id"])
    return jsonify(
        status="sent", episode_id=adventure.episode_id, scene_id=scene["scene_id"],
        delivery_status=delivery.status,
    ), 200


@admin_ops_bp.post("/api/admin/adventures/<int:adventure_id>/unlock-episode")
@require_admin_key
def unlock_specific_episode(adventure_id):
    adventure = _get_adventure(adventure_id)
    if adventure is None:
        return jsonify(error="Adventure not found"), 404
    try:
        data = UnlockEpisodeRequest.model_validate(request.get_json(silent=True))
    except ValidationError as exc:
        return jsonify(error=format_validation_error(exc)), 400
    if not adventure.sms_consent or adventure.status == AdventureStatus.OPTED_OUT:
        return jsonify(error="Adventure requires active SMS consent"), 409
    error = validate_episode_exists(data.episode_id)
    if error:
        return jsonify(error=error), 400
    story_service = StoryService()
    target = story_service.load_episode(data.episode_id)
    current = story_service.load_episode(adventure.episode_id)
    if target.get("world") != current.get("world"):
        return jsonify(error="Episode belongs to a different story"), 400
    if data.episode_id.endswith("_ep1"):
        return jsonify(status="free", episode_id=data.episode_id), 200
    if EpisodeUnlock.query.filter_by(
        phone_number=adventure.phone_number, episode_id=data.episode_id
    ).first():
        return jsonify(status="already_unlocked", episode_id=data.episode_id), 200
    db.session.add(
        EpisodeUnlock(
            phone_number=adventure.phone_number,
            episode_id=data.episode_id,
            episode_pass_id=None,
        )
    )
    next_episode = story_service.get_next_episode(adventure.episode_id)
    if (
        adventure.status == AdventureStatus.PAYWALL
        and next_episode is not None
        and next_episode["episode_id"] == data.episode_id
    ):
        adventure.status = AdventureStatus.WAITING_EPISODE
        adventure.next_episode_available_at = None
    db.session.commit()
    audit("unlock_episode", adventure_id, episode_id=data.episode_id, status=adventure.status)
    return jsonify(
        status="unlocked", episode_id=data.episode_id, adventure_status=adventure.status
    ), 200


@admin_ops_bp.get("/api/admin/analytics/questions")
@require_admin_key
def question_analytics():
    served = (
        db.session.query(
            QuestionUsage.question_id,
            func.count(QuestionUsage.id),
            func.count(func.distinct(QuestionUsage.adventure_id)),
        )
        .group_by(QuestionUsage.question_id)
        .all()
    )
    waiting = defaultdict(lambda: {"count": 0, "attempts": 0, "hints": 0})
    for adventure in Adventure.query.filter(
        Adventure.status == AdventureStatus.ACTIVE,
        Adventure.current_question_id.isnot(None),
    ):
        entry = waiting[adventure.current_question_id]
        entry["count"] += 1
        entry["attempts"] += adventure.question_attempts
        entry["hints"] += adventure.hints_used
    try:
        bank = {item["question_id"]: item for item in QuestionService().list_questions()}
    except (FileNotFoundError, ValueError):
        bank = {}
    rows = []
    for question_id, times_served, players in served:
        entry = waiting.get(question_id, {"count": 0, "attempts": 0, "hints": 0})
        meta = bank.get(question_id, {})
        rows.append({
            "question_id": question_id,
            "type": meta.get("type"),
            "difficulty": meta.get("difficulty"),
            "times_served": times_served,
            "distinct_adventures": players,
            "waiting_now": entry["count"],
            "waiting_avg_attempts": (
                round(entry["attempts"] / entry["count"], 2) if entry["count"] else None
            ),
            "waiting_hints_used": entry["hints"],
        })
    rows.sort(key=lambda row: (-row["waiting_now"], -row["times_served"], row["question_id"]))
    return jsonify(
        note=(
            "Per-answer outcomes are not stored; waiting_* metrics describe "
            "adventures currently stuck on each question."
        ),
        questions=rows,
    )


def check_health(adventure):
    """Return a list of issues; each has a code, severity, detail and repairable flag."""
    issues = []

    def issue(code, severity, detail, repairable=False):
        issues.append(
            {"code": code, "severity": severity, "detail": detail, "repairable": repairable}
        )

    service = AdventureService()
    now = service._utc_now()
    try:
        episode = service.story_service.load_episode(adventure.episode_id)
    except (FileNotFoundError, ValueError, KeyError) as exc:
        issue("missing_episode", "error", f"Episode cannot be loaded: {exc}")
        episode = None

    if (adventure.status == AdventureStatus.OPTED_OUT and adventure.sms_consent) or (
        adventure.sms_consent and is_suppressed(adventure.phone_number)
    ):
        issue("consent_mismatch", "error", "SMS consent is set for an opted-out number", True)
    if adventure.status == AdventureStatus.RELEASING_EPISODE:
        issue("stuck_releasing", "error", "Adventure is locked in RELEASING", True)
    if (
        adventure.status == AdventureStatus.WAITING_EPISODE
        and adventure.next_episode_available_at
        and not adventure.is_paused
        and (now - adventure.next_episode_available_at).total_seconds()
        > OVERDUE_RELEASE_MINUTES * 60
    ):
        issue("overdue_release", "warning", "Scheduled release is more than an hour overdue")
    if adventure.delivery_target == "child" and not adventure.parent_phone_number:
        issue("no_billing_number", "warning", "Child delivery has no parent number for billing")

    if episode is not None:
        scene = next(
            (s for s in episode["scenes"] if s["scene_id"] == adventure.current_scene_id),
            None,
        )
        if scene is None:
            issue("invalid_scene", "error", "Current scene is not in the episode", True)
        elif (
            adventure.status == AdventureStatus.ACTIVE
            and not scene.get("reveal")
            and not service.continuation_message(adventure)
        ):
            try:
                question = service.load_current_question(adventure)
            except (FileNotFoundError, KeyError, LookupError, ValueError):
                question = None
            if question is None:
                issue("invalid_question", "error", "No valid current question", True)
        try:
            number = service.story_service.get_episode_number(adventure.episode_id)
        except (KeyError, StopIteration):
            number = adventure.episode_number
        if number != adventure.episode_number:
            issue(
                "episode_number_mismatch", "warning",
                f"episode_number is {adventure.episode_number}, expected {number}", True,
            )
    return issues


@admin_ops_bp.get("/api/admin/adventures/<int:adventure_id>/health")
@require_admin_key
def adventure_health(adventure_id):
    adventure = _get_adventure(adventure_id)
    if adventure is None:
        return jsonify(error="Adventure not found"), 404
    issues = check_health(adventure)
    return jsonify(adventure_id=adventure_id, healthy=not issues, issues=issues)


REPAIR_ORDER = [
    "consent_mismatch", "stuck_releasing", "invalid_scene", "invalid_question",
    "episode_number_mismatch",
]


@admin_ops_bp.post("/api/admin/adventures/<int:adventure_id>/repair")
@require_admin_key
def repair_adventure(adventure_id):
    adventure = _get_adventure(adventure_id)
    if adventure is None:
        return jsonify(error="Adventure not found"), 404
    try:
        data = RepairRequest.model_validate(request.get_json(silent=True))
    except ValidationError as exc:
        return jsonify(error=format_validation_error(exc)), 400
    issues = {item["code"]: item for item in check_health(adventure)}
    requested = set(data.fixes)
    rejected = sorted(code for code in requested if not issues.get(code, {}).get("repairable"))
    if not requested or rejected:
        return jsonify(
            error="Fixes must name currently repairable issues",
            not_repairable=rejected,
        ), 400

    service = AdventureService()
    applied = []
    for code in REPAIR_ORDER:
        if code not in requested:
            continue
        if code == "consent_mismatch":
            adventure.sms_consent = False
            adventure.status = AdventureStatus.OPTED_OUT
            adventure.dashboard_token_hash = None
        elif code == "stuck_releasing":
            adventure.status = AdventureStatus.WAITING_EPISODE
            adventure.next_episode_available_at = service._utc_now()
        elif code == "invalid_scene":
            adventure.current_scene_id = service.story_service.get_first_scene(
                adventure.episode_id
            )["scene_id"]
        elif code == "invalid_question":
            scene = service.story_service.get_scene(
                adventure.episode_id, adventure.current_scene_id
            )
            service.select_scene_question(adventure, scene)
        elif code == "episode_number_mismatch":
            adventure.episode_number = service.story_service.get_episode_number(
                adventure.episode_id
            )
        applied.append(code)
    db.session.commit()
    audit("repair_adventure", adventure_id, fixes=",".join(applied))
    remaining = check_health(adventure)
    return jsonify(
        adventure_id=adventure_id, applied=applied, healthy=not remaining, issues=remaining
    ), 200
