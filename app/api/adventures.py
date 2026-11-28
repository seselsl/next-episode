from flask import Blueprint, jsonify, request

from app.models.adventure import Adventure
from app.services.adventure_service import AdventureService
from app.services.question_service import QuestionService
from app.services.sms_service import SmsService
from app.services.story_service import StoryService

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _scene_payload(scene):
    question = QuestionService().load_question(scene["question_id"])
    correct_key = question["correct"]
    return {
        "scene_id": scene["scene_id"],
        "message": SmsService.format_scene(scene),
        "question_id": scene["question_id"],
        "options": question["options"],
        "correct_answer": {
            "key": correct_key,
            "text": question["options"][correct_key],
        },
        "correct_message": scene["on_success"],
        "wrong_message": scene["on_failure"],
    }


def _episode_payload(episode):
    return {
        "episode_id": episode["episode_id"],
        "title": episode["title"],
        "scenes": [_scene_payload(scene) for scene in episode["scenes"]],
    }


@api_bp.get("/episodes")
def list_episodes():
    return jsonify(
        episodes=[
            _episode_payload(episode)
            for episode in StoryService().list_episodes()
        ]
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
                        **_scene_payload(scene),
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
    return jsonify(_scene_payload(scene))


@api_bp.post("/adventures/start")
def start_adventure():
    data = request.get_json(silent=True) or {}
    phone_number = data.get("phone_number")
    if not phone_number:
        return jsonify(error="phone_number is required"), 400
    episode_id = data.get("episode_id", "platform13_ep1")
    try:
        adventure = AdventureService().create_adventure(phone_number, episode_id)
    except FileNotFoundError as exc:
        return jsonify(error=str(exc)), 404
    return jsonify(adventure.to_dict()), 201


@api_bp.get("/adventures/<int:adventure_id>")
def get_adventure(adventure_id):
    from app.extensions import db

    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        return jsonify(error="Adventure not found"), 404
    return jsonify(adventure.to_dict())
