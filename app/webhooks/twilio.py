from flask import Blueprint, Response, current_app, jsonify, request
from twilio.request_validator import RequestValidator
from twilio.twiml.messaging_response import MessagingResponse

from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus, SmsDelivery
from app.services.adventure_service import AdventureService
from app.services.payment_service import PaymentService
from app.services.sms_service import SmsService

twilio_bp = Blueprint("twilio", __name__)


def handle_keyword(phone_number, body):
    keyword = str(body or "").strip().upper()
    if keyword in {"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT"}:
        adventures = Adventure.query.filter_by(phone_number=phone_number).filter(
            Adventure.status.notin_([
                AdventureStatus.COMPLETED,
                AdventureStatus.OPTED_OUT,
            ])
        ).all()
        for adventure in adventures:
            adventure.status = AdventureStatus.OPTED_OUT
            adventure.sms_consent = False
            adventure.opted_out_at = AdventureService._utc_now()
            adventure.next_available_at = None
        db.session.commit()
        current_app.logger.info(
            "SMS opt-out processed for destination %s (%s adventure(s))",
            SmsService.destination_hint(phone_number),
            len(adventures),
        )
        return (
            "You have been unsubscribed from Next Episode messages. "
            "No further story texts will be sent. Contact "
            "support@mockmate.org.uk if you need help."
        )
    if keyword in {"HELP", "INFO"}:
        return (
            "Next Episode: automated interactive story messages. "
            "Reply STOP to unsubscribe. For support, email "
            "support@mockmate.org.uk."
        )
    return None


@twilio_bp.post("/twilio/inbound")
def inbound_sms():
    sender = request.values.get("From", "unknown")
    body = request.values.get("Body", "")
    current_app.logger.info("Inbound SMS from %s: %s", sender, body)

    keyword_response = handle_keyword(sender, body)
    twiml = MessagingResponse()
    twiml.message(
        keyword_response
        or (
            f"Thanks for your message: {body}"
            if body
            else "Send a message to begin."
        )
    )
    return Response(str(twiml), mimetype="text/xml")


@twilio_bp.post("/twilio/status")
def message_status():
    auth_token = current_app.config.get("TWILIO_AUTH_TOKEN")
    signature = request.headers.get("X-Twilio-Signature", "")
    callback_url = current_app.config.get("TWILIO_STATUS_CALLBACK_URL")
    if not auth_token or not callback_url:
        current_app.logger.error(
            "Twilio status callback rejected: auth token or callback URL is missing"
        )
        return jsonify(error="Twilio status callback is not configured"), 503
    if not RequestValidator(auth_token).validate(
        callback_url, request.form.to_dict(flat=True), signature
    ):
        current_app.logger.warning(
            "Twilio status callback rejected for invalid signature"
        )
        return jsonify(error="Invalid Twilio signature"), 403

    message_sid = request.form.get("MessageSid")
    if not message_sid:
        return jsonify(error="MessageSid is required"), 400
    delivery = SmsDelivery.query.filter_by(twilio_sid=message_sid).first()
    if delivery is None:
        current_app.logger.warning(
            "Twilio status callback referenced unknown message %s", message_sid
        )
        return jsonify(status="ignored"), 200

    delivery.status = request.form.get("MessageStatus", delivery.status)
    raw_error_code = request.form.get("ErrorCode")
    delivery.error_code = int(raw_error_code) if raw_error_code else None
    delivery.error_message = request.form.get("ErrorMessage")
    db.session.commit()
    current_app.logger.info(
        "Twilio delivery updated (sid=%s, status=%s, error_code=%s)",
        delivery.twilio_sid,
        delivery.status,
        delivery.error_code,
    )
    return jsonify(status="recorded"), 200


@twilio_bp.post("/sms")
@twilio_bp.post("/twilio/reply")
def reply():
    phone_number = request.values.get("From")
    body = request.values.get("Body", "")
    if not phone_number:
        return jsonify(error="From is required"), 400

    keyword_response = handle_keyword(phone_number, body)
    if keyword_response:
        try:
            SmsService().send_sms(phone_number, keyword_response)
        except Exception:
            current_app.logger.exception(
                "Could not send keyword response to destination %s",
                SmsService.destination_hint(phone_number),
            )
        return jsonify(status="KEYWORD", message=keyword_response), 200

    service = AdventureService()
    adventure = service.load_active_adventure(phone_number)
    if adventure is None:
        return jsonify(error="Unknown phone number"), 404
    if adventure.status == AdventureStatus.COMPLETED:
        return jsonify(error="Adventure already completed"), 409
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
    return jsonify(
        {
            **adventure.to_dict(),
            "answer_result": result,
        }
    ), 200
