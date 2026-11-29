import stripe
from flask import Blueprint, Response, current_app, jsonify, request

from app.extensions import db
from app.models.adventure import (
    Adventure,
    AdventureStatus,
    SeasonPurchase,
)
from app.services.adventure_service import AdventureService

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
    if adventure.purchased:
        return jsonify(status="already_processed"), 200

    adventure.purchased = True
    episode = AdventureService().story_service.load_episode(adventure.episode_id)
    access = SeasonPurchase.query.filter_by(
        phone_number=adventure.phone_number,
        world=episode.get("world"),
        season=episode.get("season"),
    ).first()
    if access is None:
        db.session.add(
            SeasonPurchase(
                phone_number=adventure.phone_number,
                world=episode.get("world"),
                season=episode.get("season"),
                stripe_session_id=checkout_session.get("id"),
            )
        )
    db.session.commit()
    if adventure.status == AdventureStatus.PAYWALL:
        AdventureService().load_next_scene(adventure, bypass_paywall=True)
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
