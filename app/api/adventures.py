from flask import Blueprint, jsonify, request

from app.extensions import limiter
from app.models.adventure import Adventure
from app.services.adventure_service import AdventureService
from app.services.phone_service import normalize_phone_number
from app.services.question_service import QuestionService
from app.services.sms_service import SmsService
from app.services.story_message_lengths import UK_GBP_PER_SEGMENT, episode_message_lengths
from app.services.story_service import StoryService

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _scene_payload(scene, question_service=None):
    question_service = question_service or QuestionService()
    if scene.get("reveal"):
        payload = {
            "scene_id": scene["scene_id"],
            "message": scene["message"],
            "reveal": True,
            "question_id": None,
            "options": {},
            "correct_answer": None,
            "correct_message": None,
            "wrong_message": None,
        }
        if "sms_split_before" in scene:
            payload["message_parts"] = SmsService.format_scene_messages(scene)
        return payload
    question_id = scene.get("question_id")
    if question_id:
        question = question_service.load_question(question_id)
        message = SmsService.format_scene(scene, question)
    else:
        candidates = [
            item
            for item in question_service.list_questions()
            if item["type"] == scene["question_type"]
        ]
        preferred = [
            item
            for item in candidates
            if item["difficulty"] == scene["difficulty"]
        ]
        question = sorted(
            preferred or candidates,
            key=lambda item: item["question_id"],
        )[0]
        message = SmsService.format_scene(scene, question)
    correct_key = question.get("correct") if question else None
    available_questions = [
        {
            "question_id": item["question_id"],
            "difficulty": item["difficulty"],
            "question": item["question"],
            "options": item["options"],
            "correct": item.get("correct"),
            "hint": item["hint"],
        }
        for item in question_service.list_questions()
        if question
        and (
            item["question_id"] == question["question_id"]
            or (
                scene.get("question_type")
                and item["type"] == scene["question_type"]
            )
        )
    ]
    return {
        "scene_id": scene["scene_id"],
        "message": message,
        "question_id": question_id,
        "preview_question_id": question["question_id"] if question else None,
        "question_type": scene.get("question_type"),
        "difficulty": scene.get("difficulty"),
        "randomized": bool(scene.get("question_type")),
        "options": question["options"] if question else {},
        "available_questions": available_questions,
        "correct_answer": {
            "key": correct_key,
            "text": question["options"][correct_key],
        } if correct_key else None,
        "correct_message": scene["on_success"],
        "wrong_message": (
            (
                SmsService.format_wrong_completion(scene, question)
                if scene.get("on_wrong_complete")
                else SmsService.format_answer_reveal(question, scene["on_success"])
            )
            if question and question["type"] != "story_choice"
            else None
        ),
    }


def _episode_payload(episode):
    question_service = StoryService().question_service_for_episode(
        episode["episode_id"]
    )
    return {
        "episode_id": episode["episode_id"],
        "title": episode["title"],
        "world": episode.get("world"),
        "season": episode.get("season"),
        "scenes": [
            _scene_payload(scene, question_service)
            for scene in episode["scenes"]
        ],
    }


@api_bp.get("/episodes")
def list_episodes():
    return jsonify(
        episodes=[
            _episode_payload(episode)
            for episode in StoryService().list_episodes()
        ]
    )


@api_bp.get("/episodes/message-lengths")
def get_story_message_lengths():
    story_service = StoryService()
    return jsonify(
        episodes=[
            episode_message_lengths(
                episode,
                story_service.question_service_for_episode(episode["episode_id"]),
            )
            for episode in story_service.list_episodes()
        ]
    )


@api_bp.get("/episodes/sms-report")
def get_episode_sms_report():
    story_service = StoryService()
    episodes = sorted(
        story_service.list_episodes(),
        key=lambda episode: (
            episode["world"],
            int(episode["season"]),
            int(episode["episode_id"].rsplit("_ep", 1)[1]),
        ),
    )
    rows = []
    for episode in episodes:
        question_service = story_service.question_service_for_episode(
            episode["episode_id"]
        )
        question_types = {
            question["question_id"]: question["type"]
            for question in question_service.list_questions()
        }
        lengths = episode_message_lengths(episode, question_service)
        for scene in lengths["scenes"]:
            for message in scene["messages"]:
                question_id = message["question_id"]
                rows.append({
                    "episode_id": episode["episode_id"],
                    "episode_number": int(episode["episode_id"].rsplit("_ep", 1)[1]),
                    "episode_title": episode["title"],
                    "world": episode["world"],
                    "season": episode["season"],
                    "scene_id": scene["scene_id"],
                    "question_id": question_id,
                    "interaction_type": question_types[question_id] if question_id else "reveal",
                    "previous_question_id": message["previous_question_id"],
                    "message_kind": message["kind"],
                    "message": message["message"],
                    "message_length": message["characters"],
                    "encoding": message["encoding"],
                    "segments": message["segments"],
                    "estimated_uk_cost_gbp": message["estimated_uk_cost_gbp"],
                })
    return jsonify(uk_gbp_per_segment=str(UK_GBP_PER_SEGMENT), rows=rows)


@api_bp.get("/stories/<story_id>/message-lengths")
def get_story_message_lengths_by_story(story_id):
    story_service = StoryService()
    episodes = [
        episode for episode in story_service.list_episodes()
        if episode.get("world") == story_id
    ]
    if not episodes:
        return jsonify(error=f"Story '{story_id}' not found"), 404
    return jsonify(
        story_id=story_id,
        episodes=[
            episode_message_lengths(
                episode,
                story_service.question_service_for_episode(episode["episode_id"]),
            )
            for episode in episodes
        ],
    )


@api_bp.get("/episodes/<episode_id>")
def get_episode(episode_id):
    story_service = StoryService()
    try:
        episode = story_service.load_episode(episode_id)
    except FileNotFoundError as episode_error:
        for candidate in story_service.list_episodes():
            scene = next(
                (
                    item
                    for item in candidate["scenes"]
                    if item["scene_id"] == episode_id
                ),
                None,
            )
            if scene is not None:
                return jsonify(
                    {
                        "episode_id": candidate["episode_id"],
                        **_scene_payload(
                            scene,
                            story_service.question_service_for_episode(
                                candidate["episode_id"]
                            ),
                        ),
                    }
                )
        return jsonify(error=str(episode_error)), 404
    return jsonify(_episode_payload(episode))


@api_bp.get("/episodes/<episode_id>/scenes/<scene_id>")
def get_episode_scene(episode_id, scene_id):
    story_service = StoryService()
    try:
        scene = story_service.get_scene(episode_id, scene_id)
    except (FileNotFoundError, KeyError) as exc:
        return jsonify(error=str(exc)), 404
    return jsonify(
        _scene_payload(
            scene,
            story_service.question_service_for_episode(episode_id),
        )
    )


@api_bp.get("/metrics")
def get_metrics():
    from sqlalchemy import func

    from app.extensions import db
    from app.models.adventure import (
        AdventureStatus,
        EpisodeCompletion,
        EpisodePass,
        EpisodeUnlock,
        QuestionUsage,
        SeasonPurchase,
    )

    started = db.session.query(func.count(Adventure.id)).scalar() or 0
    completed = db.session.query(func.count(EpisodeCompletion.id)).scalar() or 0
    episode_one_completions = (
        db.session.query(func.count(EpisodeCompletion.id))
        .filter(EpisodeCompletion.episode_number == 1, EpisodeCompletion.season == 1)
        .scalar()
        or 0
    )
    questions_sent = db.session.query(func.count(QuestionUsage.id)).scalar() or 0
    questions_answered = (
        db.session.query(func.coalesce(func.sum(Adventure.questions_answered), 0)).scalar()
        or 0
    )
    hints_used = (
        db.session.query(func.coalesce(func.sum(Adventure.hints_used), 0)).scalar() or 0
    )
    season_completed = (
        db.session.query(func.count(Adventure.id))
        .filter(
            Adventure.episode_id == "platform13_ep5",
            Adventure.status == AdventureStatus.COMPLETED,
        )
        .scalar()
        or 0
    )
    legacy_purchases = db.session.query(func.count(SeasonPurchase.id)).scalar() or 0
    pass_purchases_total = db.session.query(func.count(EpisodePass.id)).scalar() or 0
    legacy_package_purchases = dict(
        db.session.query(
            SeasonPurchase.package, func.count(SeasonPurchase.id)
        )
        .group_by(SeasonPurchase.package)
        .all()
    )
    pass_package_purchases = dict(
        db.session.query(
            EpisodePass.product, func.count(EpisodePass.id)
        )
        .group_by(EpisodePass.product)
        .all()
    )
    pass_episode_completions = {
        product: (
            db.session.query(func.count(EpisodeCompletion.id))
            .join(
                EpisodeUnlock,
                (EpisodeUnlock.phone_number == EpisodeCompletion.phone_number)
                & (EpisodeUnlock.episode_id == EpisodeCompletion.episode_id),
            )
            .join(EpisodePass, EpisodePass.id == EpisodeUnlock.episode_pass_id)
            .filter(EpisodePass.product == product)
            .scalar()
            or 0
        )
        for product in (
            "PASS_7_EPISODES",
            "PASS_30_EPISODES",
            "PASS_FULL_SEASON",
        )
    }
    paywall_reached = (
        db.session.query(func.count(Adventure.id))
        .filter(Adventure.episode_id.in_(["platform13_ep1", "platform13_split_ep1"]))
        .filter(
            (Adventure.status == AdventureStatus.PAYWALL)
            | Adventure.purchased.is_(True)
        )
        .scalar()
        or 0
    )

    rate = lambda count, total: round(count / total, 4) if total else 0.0
    return jsonify(
        adventures_started=started,
        episodes_completed=completed,
        episode_completion_rate=rate(episode_one_completions, started),
        questions_sent=questions_sent,
        questions_completed=questions_answered,
        question_completion_rate=rate(questions_answered, questions_sent),
        hints_used=hints_used,
        hint_usage_rate=rate(hints_used, questions_sent),
        seasons_completed=season_completed,
        season_completion_rate=rate(season_completed, started),
        purchases=legacy_purchases + pass_purchases_total,
        purchase_conversion_rate=rate(
            legacy_purchases + pass_purchases_total, paywall_reached
        ),
        package_purchases={
            "standard": legacy_package_purchases.get("standard", 0),
            **pass_package_purchases,
        },
        package_episode_completions={
            "standard": (
                db.session.query(func.count(EpisodeCompletion.id))
                .join(
                    SeasonPurchase,
                    SeasonPurchase.phone_number
                    == EpisodeCompletion.phone_number,
                )
                .filter(
                    SeasonPurchase.package == "standard",
                    SeasonPurchase.world == EpisodeCompletion.world,
                    SeasonPurchase.season == EpisodeCompletion.season,
                )
                .scalar()
                or 0
            ),
            **pass_episode_completions,
        },
    )


@api_bp.post("/adventures/start")
@limiter.limit("5 per minute;30 per hour")
def start_adventure():
    data = request.get_json(silent=True) or {}
    phone_number = normalize_phone_number(data.get("phone_number"))
    if not phone_number:
        return jsonify(error="phone_number is required"), 400
    sms_consent = data.get("sms_consent") is True
    if not sms_consent:
        return jsonify(error="sms_consent must be true"), 400
    player_name = str(data.get("name", "")).strip() or None
    delivery_target = data.get("delivery_target", "parent")
    parent_phone_number = data.get("parent_phone_number") or None
    delivery_time = data.get("delivery_time", "19:13")
    delivery_timezone = data.get(
        "delivery_timezone", "Europe/London"
    )
    episode_id = data.get("episode_id", "platform13_split_ep1")
    try:
        adventure = AdventureService().create_adventure(
            phone_number,
            episode_id,
            player_name,
            sms_consent=True,
            delivery_target=delivery_target,
            delivery_time=delivery_time,
            delivery_timezone=delivery_timezone,
            parent_phone_number=parent_phone_number,
        )
    except FileNotFoundError as exc:
        return jsonify(error=str(exc)), 404
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    payload = adventure.to_dict()
    if getattr(adventure, "opening_message_status", None) == "reused":
        payload["dashboard_link_status"] = "not_sent_existing_adventure"
    else:
        from app.parent import try_send_dashboard_link

        payload["dashboard_link_status"] = try_send_dashboard_link(adventure)
    return jsonify(payload), 201


@api_bp.get("/adventures/<int:adventure_id>")
def get_adventure(adventure_id):
    from app.extensions import db

    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        return jsonify(error="Adventure not found"), 404
    return jsonify(adventure.to_dict())
