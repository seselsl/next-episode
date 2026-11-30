from flask import Blueprint, Response, current_app, jsonify, request
from twilio.request_validator import RequestValidator
from twilio.twiml.messaging_response import MessagingResponse

from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus, SmsDelivery
from app.services.adventure_service import AdventureService
from app.services.payment_service import PaymentService
from app.services.phone_service import incoming_phone_number, normalize_phone_number
from app.services.sms_service import SmsService

twilio_bp = Blueprint("twilio", __name__)


def reply_response(payload, status=200):
    if request.values.get("MessageSid") or request.values.get("SmsSid"):
        twiml = MessagingResponse()
        if status >= 400 and payload.get("error"):
            twiml.message(payload["error"])
        return Response(str(twiml), mimetype="text/xml")
    return jsonify(payload), status


def handle_keyword(phone_number, body):
    keyword = str(body or "").strip().upper()
    if keyword in {"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT"}:
        normalized_phone_number = normalize_phone_number(phone_number)
        adventures = Adventure.query.filter(
            Adventure.status.notin_([
                AdventureStatus.COMPLETED,
                AdventureStatus.OPTED_OUT,
            ])
        ).all()
        adventures = [
            adventure
            for adventure in adventures
            if normalize_phone_number(adventure.phone_number)
            == normalized_phone_number
        ]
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
    return reply()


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
    phone_number = incoming_phone_number(request.values)
    body = request.values.get("Body", "")
    if not phone_number:
        return reply_response({"error": "From is required"}, 400)

    keyword_response = handle_keyword(phone_number, body)
    if keyword_response:
        try:
            SmsService().send_sms(phone_number, keyword_response)
        except Exception:
            current_app.logger.exception(
                "Could not send keyword response to destination %s",
                SmsService.destination_hint(phone_number),
            )
        return reply_response({"status": "KEYWORD", "message": keyword_response})

    service = AdventureService()
    adventure = service.load_active_adventure(phone_number)
    if body.strip().upper() in {"BUY", "NEXT"}:
        if adventure is None:
            recent_adventures = Adventure.query.order_by(
                Adventure.started_at.desc()
            ).all()
            adventure = next(
                (
                    candidate
                    for candidate in recent_adventures
                    if normalize_phone_number(candidate.phone_number)
                    == phone_number
                ),
                None,
            )
        if adventure is None:
            return reply_response({"error": "Unknown phone number"}, 404)
        episode = service.story_service.load_episode(adventure.episode_id)
        season = episode.get("season", 1)
        story_title = episode.get("story_title", "Platform 13")
        purchase = service.get_season_purchase(
            adventure.phone_number, adventure.episode_id
        )
        if purchase:
            result = service.request_next_episode(adventure)
            if result == "waiting":
                SmsService().send_sms(
                    adventure.phone_number,
                    (
                        "Your next episode is scheduled for "
                        f"{adventure.next_episode_available_at.isoformat()}."
                    ),
                )
            elif result == "started":
                pass
            elif result == "season_complete":
                SmsService().send_sms(
                    adventure.phone_number,
                    "You have completed the current season.",
                )
            elif result == "active":
                SmsService().send_sms(
                    adventure.phone_number,
                    "Your current episode is still active. Reply to its question.",
                )
            return reply_response({
                "status": result.upper(),
                "package": purchase.package,
                "season": season,
            })

        try:
            purchase_url = PaymentService.purchase_url(adventure)
        except RuntimeError as exc:
            return reply_response({"error": str(exc)}, 503)
        SmsService().send_sms(
            adventure.phone_number,
            (
                (
                    f"Unlock the full {story_title} Season {season} "
                    f"adventure for 4.99 pounds.\n\n{purchase_url}"
                )
                if episode.get("world") == "christmas_winter_wonderland"
                else (
                    f"Choose your {story_title} Season {season} package:\n\n"
                    "Standard: 1.99 pounds, one episode per day\n"
                    "Priority: 3.99 pounds, instant season access\n\n"
                    f"{purchase_url}"
                )
            ),
        )
        return reply_response({
            "status": "PURCHASE_OPTIONS",
            "checkout_url": purchase_url,
            "season": season,
        })
    if adventure is None:
        return reply_response({"error": "Unknown phone number"}, 404)
    if adventure.status == AdventureStatus.COMPLETED:
        return reply_response({"error": "Adventure already completed"}, 409)
    if adventure.status == AdventureStatus.PAYWALL:
        return reply_response({
            "status": AdventureStatus.PAYWALL,
            "message": (
                "Reply BUY or NEXT to unlock the full Christmas adventure "
                "for 4.99 pounds."
                if adventure.episode_id.startswith("winter_wonderland_")
                else (
                    "Reply BUY or NEXT to choose Standard at 1.99 pounds or "
                    "Priority at 3.99 pounds."
                )
            ),
        })

    result = service.process_answer(adventure, body)
    if result == "invalid":
        return reply_response({
            "status": "INVALID",
            "message": "Please reply with a valid answer",
        })
    return reply_response({
        **adventure.to_dict(),
        "answer_result": result,
    })
