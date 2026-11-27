from flask import Blueprint, jsonify, request

from app.models.adventure import AdventureStatus
from app.services.adventure_service import AdventureService

twilio_bp = Blueprint("twilio", __name__)


@twilio_bp.post("/twilio/reply")
def reply():
    phone_number = request.values.get("From")
    body = request.values.get("Body", "")
    if not phone_number:
        return jsonify(error="From is required"), 400

    service = AdventureService()
    adventure = service.load_active_adventure(phone_number)
    if adventure is None:
        return jsonify(error="Unknown phone number"), 404
    if adventure.status == AdventureStatus.COMPLETED:
        return jsonify(error="Adventure already completed"), 409
    if adventure.status == AdventureStatus.PENALTY:
        if body.strip().upper() == "RESUME":
            adventure = service.resume_adventure(adventure)
            return jsonify(adventure.to_dict()), 200
        return jsonify(status="PENALTY", message="Next clue not available yet"), 200

    result = service.validate_answer(adventure, body)
    if result == "invalid":
        return jsonify(status="INVALID", message="Please reply with a valid answer"), 200
    if result == "wrong":
        scene = service.story_service.get_scene(adventure.episode_id, adventure.current_scene_id)
        adventure = service.apply_penalty(adventure, scene["on_failure"])
        return jsonify(adventure.to_dict()), 200

    scene = service.story_service.get_scene(adventure.episode_id, adventure.current_scene_id)
    adventure = service.advance_scene(adventure, scene["on_success"])
    return jsonify(adventure.to_dict()), 200
