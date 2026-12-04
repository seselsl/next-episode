from flask import Blueprint, Response, current_app, jsonify, request
from sqlalchemy.exc import SQLAlchemyError
from twilio.request_validator import RequestValidator
from twilio.twiml.messaging_response import MessagingResponse

from app.extensions import db
from app.models.adventure import (
    Adventure,
    AdventureStatus,
    SmsDelivery,
    SmsMessageLog,
)
from app.services.adventure_service import AdventureService
from app.services.payment_service import PaymentService
from app.services.phone_service import incoming_phone_number, normalize_phone_number
from app.services.retention_service import add_suppression, remove_suppression
from app.services.sms_service import SmsService

twilio_bp = Blueprint("twilio", __name__)


def reply_response(payload, status=200):
    if request.values.get("MessageSid") or request.values.get("SmsSid"):
        twiml = MessagingResponse()
        if status >= 400 and payload.get("error"):
            twiml.message(payload["error"])
            db.session.add(
                SmsMessageLog(
                    direction="outbound",
                    phone_number=incoming_phone_number(request.values),
                    status="twiml_response",
                    body_length=len(payload["error"]),
                )
            )
            db.session.commit()
        return Response(str(twiml), mimetype="text/xml")
    return jsonify(payload), status


def handle_keyword(phone_number, body):
    keyword = str(body or "").strip().upper()
    if keyword in {"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT"}:
        normalized_phone_number = normalize_phone_number(phone_number)
        adventures = Adventure.query.filter(
            Adventure.sms_consent.is_(True)
            | (Adventure.status != AdventureStatus.OPTED_OUT)
        ).all()
        # A STOP from either the story phone or the parent phone ends all messaging.
        adventures = [
            adventure
            for adventure in adventures
            if normalized_phone_number is not None
            and normalized_phone_number
            in {
                normalize_phone_number(adventure.phone_number),
                normalize_phone_number(adventure.parent_phone_number),
            }
        ]
        for adventure in adventures:
            adventure.status = AdventureStatus.OPTED_OUT
            adventure.sms_consent = False
            adventure.opted_out_at = AdventureService._utc_now()
            adventure.next_available_at = None
            adventure.dashboard_token_hash = None
        add_suppression(normalized_phone_number)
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
    if keyword in {"START", "UNSTOP"}:
        remove_suppression(phone_number)
        db.session.commit()
        return (
            "Next Episode: you can receive messages again. Sign up at our website "
            "to start a new adventure. Reply STOP to opt out."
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
    SmsMessageLog.query.filter_by(
        direction="outbound", twilio_sid=message_sid
    ).update({"status": delivery.status})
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
    message_sid = request.values.get("MessageSid") or request.values.get("SmsSid")
    db.session.add(
        SmsMessageLog(
            direction="inbound",
            phone_number=phone_number,
            twilio_sid=message_sid,
            status="received",
            body_length=len(body),
        )
    )
    db.session.commit()
    if not phone_number:
        return reply_response({"error": "From is required"}, 400)

    keyword_response = handle_keyword(phone_number, body)
    if keyword_response:
        try:
            SmsService().send_sms(
                phone_number, keyword_response, allow_suppressed=True
            )
        except SQLAlchemyError:
            raise
        except Exception:
            current_app.logger.exception(
                "Could not send keyword response to destination %s",
                SmsService.destination_hint(phone_number),
            )
        else:
            db.session.commit()
        return reply_response({"status": "KEYWORD", "message": keyword_response})

    service = AdventureService()
    adventure = service.load_active_adventure(phone_number)
    if body.strip().upper() in {"BUY", "NEXT"}:
        keyword = body.strip().upper()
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
            current_app.logger.warning(
                "BUY/NEXT lookup failed: destination=%s",
                SmsService.destination_hint(phone_number),
            )
            return reply_response({"error": "Unknown phone number"}, 404)
        episode = service.story_service.load_episode(adventure.episode_id)
        season = episode.get("season", 1)
        story_title = episode.get("story_title", "Platform 13")
        continuation = service.continuation_message(adventure)
        if (
            keyword == "BUY"
            and continuation
            and service.story_service.get_next_episode(adventure.episode_id) is None
        ):
            SmsService().send_sms(adventure.phone_number, continuation)
            db.session.commit()
            return reply_response({"status": "AWAITING_CONTINUATION", "season": season})
        state_before = {
            "episode_id": adventure.episode_id,
            "scene_id": adventure.current_scene_id,
            "status": adventure.status,
            "next_episode_available_at": (
                adventure.next_episode_available_at
            ),
            "deliveries": SmsDelivery.query.filter_by(
                phone_number=adventure.phone_number
            ).count(),
        }
        if keyword == "NEXT":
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
            elif result == "awaiting_continuation":
                SmsService().send_sms(
                    adventure.phone_number,
                    service.continuation_message(adventure),
                )
            if result != "purchase_required":
                db.session.commit()
                state_after = {
                    "episode_id": adventure.episode_id,
                    "scene_id": adventure.current_scene_id,
                    "status": adventure.status,
                    "next_episode_available_at": (
                        adventure.next_episode_available_at
                    ),
                    "deliveries": SmsDelivery.query.filter_by(
                        phone_number=adventure.phone_number
                    ).count(),
                }
                current_app.logger.info(
                    "BUY/NEXT processed: destination=%s adventure_id=%s "
                    "world=%s season=%s episode=%s scene_before=%s scene_after=%s "
                    "status_before=%s status_after=%s result=%s db_changed=%s",
                    SmsService.destination_hint(phone_number),
                    adventure.id,
                    episode.get("world"),
                    season,
                    state_before["episode_id"],
                    state_before["scene_id"],
                    state_after["scene_id"],
                    state_before["status"],
                    state_after["status"],
                    result,
                    state_before != state_after,
                )
                return reply_response({
                    "status": result.upper(),
                    "season": service.story_service.load_episode(
                        adventure.episode_id
                    ).get("season", 1),
                })

        purchase_episode = service.purchase_episode(adventure)
        season = purchase_episode.get("season", 1)
        story_title = purchase_episode.get("story_title", "Platform 13")
        public_base_url = current_app.config.get("PUBLIC_BASE_URL")
        if not public_base_url:
            return reply_response(
                {"error": "Set PUBLIC_BASE_URL to enable the Adventure Centre"},
                503,
            )
        try:
            public_base_url = PaymentService._validated_base_url(public_base_url)
            purchase_url = PaymentService.purchase_url(adventure)
        except RuntimeError as exc:
            return reply_response({"error": str(exc)}, 503)
        billing_phone = adventure.billing_phone_number
        child_notice = "Next Episode: ask a parent or guardian to unlock more episodes."
        if billing_phone is None:
            SmsService().send_sms(adventure.phone_number, child_notice)
            db.session.commit()
            return reply_response({"status": "PARENT_REQUIRED", "season": season})
        delivery = SmsService().send_sms(
            billing_phone,
            f"Next Episode: choose a 7 Episode Pass (GBP 2.99), 30 Episode Pass "
            f"(GBP 8.99), or Full Season Pass (GBP 20.99) for "
            f"{story_title} Season {season} in the Adventure Centre:\n"
            f"{purchase_url}\nReply STOP to opt out."
        )
        if billing_phone != adventure.phone_number:
            SmsService().send_sms(adventure.phone_number, child_notice)
        db.session.commit()
        deliveries_after = SmsDelivery.query.filter_by(
            phone_number=adventure.phone_number
        ).count()
        current_app.logger.info(
            "BUY/NEXT purchase options sent: destination=%s "
            "adventure_id=%s world=%s season=%s episode=%s scene=%s "
            "status=%s product=unpaid delivery_sid=%s delivery_status=%s "
            "db_changed=%s adventure_changed=%s",
            SmsService.destination_hint(phone_number),
            adventure.id,
            episode.get("world"),
            season,
            adventure.episode_id,
            adventure.current_scene_id,
            adventure.status,
            getattr(delivery, "sid", None),
            getattr(delivery, "status", None),
            deliveries_after != state_before["deliveries"],
            False,
        )
        return reply_response({
            "status": "ADVENTURE_CENTRE",
            "website": public_base_url,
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
                (
                    "Ask a parent or guardian to unlock more episodes."
                    if adventure.delivery_target == "child"
                    else "Choose an episode pass in the Adventure Centre."
                    if adventure.episode_id.startswith("winter_wonderland_")
                    else (
                        "Visit the Adventure Centre to choose an episode pass."
                    )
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
