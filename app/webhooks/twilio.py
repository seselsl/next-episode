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
        return jsonify(status="PENALTY", message="Next clue not available yet"), 200

    result = service.validate_answer(adventure, body)
    if result == "invalid":
        return jsonify(status="INVALID", message="Please reply with a valid answer"), 200
    if result == "wrong":
        adventure = service.apply_penalty(adventure)
        return jsonify(adventure.to_dict()), 200

    scene = service.story_service.get_scene(adventure.episode_id, adventure.current_scene_id)
    service.sms_service.send_success(adventure.phone_number, scene["success_message"])
    adventure = service.advance_scene(adventure)
    return jsonify(adventure.to_dict()), 200
