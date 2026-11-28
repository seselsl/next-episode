from flask import Blueprint, Response, current_app, jsonify, request
from twilio.twiml.messaging_response import MessagingResponse

from app.models.adventure import AdventureStatus
from app.services.adventure_service import AdventureService
from app.services.payment_service import PaymentService
from app.services.sms_service import SmsService

twilio_bp = Blueprint("twilio", __name__)


@twilio_bp.post("/twilio/inbound")
def inbound_sms():
    sender = request.values.get("From", "unknown")
    body = request.values.get("Body", "")
    current_app.logger.info("Inbound SMS from %s: %s", sender, body)

    twiml = MessagingResponse()
    twiml.message(f"Thanks for your message: {body}" if body else "Send a message to begin.")
    return Response(str(twiml), mimetype="text/xml")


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
    if adventure.status == AdventureStatus.PAYWALL:
        if body.strip().upper() == "BUY":
            try:
                session = PaymentService().create_checkout_session(adventure)
            except RuntimeError as exc:
                current_app.logger.warning("Stripe Checkout is not configured: %s", exc)
                return jsonify(error=str(exc)), 503
            SmsService().send_sms(
                adventure.phone_number,
                f"Complete your Episode 1 purchase: {session.url}",
            )
            return jsonify(
                status=AdventureStatus.PAYWALL,
                checkout_url=session.url,
            ), 200
        return jsonify(
            status=AdventureStatus.PAYWALL,
            message="Reply BUY to unlock the rest of Episode 1.",
        ), 200

    result = service.process_answer(adventure, body)
    if result == "invalid":
        return jsonify(status="INVALID", message="Please reply with a valid answer"), 200
    if result == "wrong":
        return jsonify(adventure.to_dict()), 200

    return jsonify(adventure.to_dict()), 200
