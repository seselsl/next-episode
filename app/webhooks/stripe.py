import stripe
from flask import Blueprint, Response, current_app, jsonify, request

from app.extensions import db
from app.models.adventure import (
    Adventure,
    AdventureStatus,
    SeasonPurchase,
)
from app.services.adventure_service import AdventureService
from app.services.payment_service import package_price
from app.services.sms_service import SmsService

stripe_bp = Blueprint("stripe", __name__, url_prefix="/stripe")


@stripe_bp.post("/webhook")
def stripe_webhook():
    webhook_secret = current_app.config.get("STRIPE_WEBHOOK_SECRET")
    if not webhook_secret:
        return jsonify(error="Stripe webhook is not configured"), 503

    signature = request.headers.get("Stripe-Signature", "")
    try:
        event = stripe.Webhook.construct_event(
            request.get_data(), signature, webhook_secret
        )
    except (ValueError, stripe.SignatureVerificationError):
        return jsonify(error="Invalid Stripe webhook signature or payload"), 400

    if event["type"] not in (
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
    ):
        return jsonify(status="ignored"), 200

    checkout_session = event["data"]["object"]
    if checkout_session.get("payment_status") != "paid":
        return jsonify(status="payment_pending"), 200

    metadata = checkout_session.get("metadata") or {}
    try:
        adventure_id = int(metadata["adventure_id"])
    except (KeyError, TypeError, ValueError):
        current_app.logger.error("Paid Stripe Checkout session has no valid adventure_id")
        return jsonify(error="Checkout session is missing adventure metadata"), 400

    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        current_app.logger.error(
            "Paid Stripe Checkout session references missing adventure %s",
            adventure_id,
        )
        return jsonify(error="Adventure not found"), 404
    package = metadata.get("package")
    if package not in {"standard", "priority"}:
        return jsonify(error="Checkout session has invalid package metadata"), 400
    episode = AdventureService().story_service.load_episode(adventure.episode_id)
    access = SeasonPurchase.query.filter_by(
        phone_number=adventure.phone_number,
        world=episode.get("world"),
        season=episode.get("season"),
    ).first()
    if access is not None:
        adventure.purchased = True
        adventure.checkout_package = None
        adventure.checkout_session_id = None
        adventure.checkout_url = None
        adventure.checkout_started_at = None
        db.session.commit()
        if adventure.status == AdventureStatus.PAYWALL:
            AdventureService().activate_purchase(adventure)
        return jsonify(status="already_processed"), 200
    try:
        expected_amount = package_price(episode.get("world"), package)
    except ValueError:
        return jsonify(error="Checkout session has invalid package metadata"), 400
    if (
        int(metadata.get("amount_pence", 0)) != expected_amount
        or metadata.get("currency") != "gbp"
    ):
        return jsonify(error="Checkout metadata amount does not match package"), 400
    adventure.purchased = True
    db.session.add(
        SeasonPurchase(
            phone_number=adventure.phone_number,
            world=episode.get("world"),
            season=episode.get("season"),
            package=package,
            amount_pence=expected_amount,
            currency="gbp",
            stripe_session_id=checkout_session.get("id"),
            stripe_payment_id=checkout_session.get("payment_intent"),
            purchased_at=AdventureService._utc_now(),
        )
    )
    adventure.checkout_package = None
    adventure.checkout_session_id = None
    adventure.checkout_url = None
    adventure.checkout_started_at = None
    db.session.commit()
    result = None
    if adventure.status == AdventureStatus.PAYWALL:
        result = AdventureService().activate_purchase(adventure)
        access_name = (
            "Christmas whole-season access"
            if episode.get("world") == "christmas_winter_wonderland"
            else f"{package.title()} Traveller access"
        )
        SmsService().send_sms(
            adventure.phone_number,
            (
                f"Payment confirmed. {access_name} is "
                "active for this season."
                + (
                    f" Your next episode is available at "
                    f"{adventure.next_episode_available_at.isoformat()}."
                    if result == "waiting"
                    else ""
                )
            ),
        )
    current_app.logger.info("Payment completed; unlocked adventure %s", adventure_id)
    return jsonify(status="unlocked"), 200


@stripe_bp.get("/checkout/success")
def checkout_success():
    return Response(
        "Payment received. Your next scene will arrive by SMS.",
        mimetype="text/plain",
    )


@stripe_bp.get("/checkout/cancel")
def checkout_cancel():
    return Response(
        "Checkout cancelled. Reply BUY or NEXT when you are ready to try again.",
        mimetype="text/plain",
    )
