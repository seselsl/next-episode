from flask import Blueprint, jsonify, request

from app.models.adventure import Adventure
from app.services.adventure_service import AdventureService

api_bp = Blueprint("api", __name__, url_prefix="/api")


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
