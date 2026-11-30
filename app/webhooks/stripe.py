import stripe
from flask import Blueprint, Response, current_app, jsonify, request

from app.extensions import db
from app.models.adventure import (
    Adventure,
    AdventureStatus,
    SeasonPurchase,
)
from app.services.adventure_service import AdventureService
from app.services.payment_service import (
    collection_price,
    package_price,
    split_collection_price,
)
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
    episode = AdventureService().story_service.load_episode(adventure.episode_id)
    package = metadata.get("package")
    if package not in {"standard", "collection"}:
        return jsonify(error="Checkout session has invalid package metadata"), 400
    if (
        metadata.get("phone_number")
        and metadata["phone_number"] != adventure.phone_number
    ):
        return jsonify(error="Checkout session customer does not match adventure"), 400

    if package == "collection":
        world = metadata.get("world")
        try:
            seasons = sorted({
                int(value)
                for value in str(metadata.get("season_list", "")).split(",")
                if value.strip()
            })
            expected_amount = collection_price(world, seasons)
        except (TypeError, ValueError):
            return jsonify(error="Checkout session has invalid collection metadata"), 400
        if metadata.get("bundle_id") != f"{world}-collection":
            return jsonify(error="Checkout session has invalid bundle metadata"), 400
        allocations = split_collection_price(expected_amount, len(seasons))
    else:
        world = metadata.get("world") or episode.get("world")
        try:
            seasons = [int(metadata.get("season") or episode.get("season", 1))]
        except (TypeError, ValueError):
            return jsonify(error="Checkout session has invalid season metadata"), 400
        try:
            expected_amount = package_price(world, package)
        except ValueError:
            return jsonify(error="Checkout session has invalid package metadata"), 400
        allocations = [expected_amount]

    try:
        metadata_amount = int(metadata.get("amount_pence", 0))
    except (TypeError, ValueError):
        metadata_amount = 0
    if metadata_amount != expected_amount or metadata.get("currency") != "gbp":
        return jsonify(error="Checkout metadata amount does not match package"), 400

    grants = []
    now = AdventureService._utc_now()
    for season, amount_pence in zip(seasons, allocations):
        existing = SeasonPurchase.query.filter_by(
            phone_number=adventure.phone_number,
            world=world,
            season=season,
        ).first()
        if existing is not None:
            continue
        session_id = checkout_session.get("id")
        payment_id = checkout_session.get("payment_intent")
        if len(seasons) > 1:
            session_id = f"{session_id}:{season}" if session_id else None
            payment_id = f"{payment_id}:{season}" if payment_id else None
        db.session.add(
            SeasonPurchase(
                phone_number=adventure.phone_number,
                world=world,
                season=season,
                package="standard",
                amount_pence=amount_pence,
                currency="gbp",
                stripe_session_id=session_id,
                stripe_payment_id=payment_id,
                purchased_at=now,
            )
        )
        grants.append(season)

    current_season_owned = SeasonPurchase.query.filter_by(
        phone_number=adventure.phone_number,
        world=episode.get("world"),
        season=episode.get("season"),
    ).first() is not None or (
        world == episode.get("world")
        and int(episode.get("season", 1)) in grants
    )
    if current_season_owned:
        adventure.purchased = True
    adventure.checkout_package = None
    adventure.checkout_session_id = None
    adventure.checkout_url = None
    adventure.checkout_started_at = None
    db.session.commit()
    if not grants:
        if adventure.status == AdventureStatus.PAYWALL and current_season_owned:
            AdventureService().activate_purchase(adventure)
        return jsonify(status="already_processed"), 200

    result = None
    if adventure.status == AdventureStatus.PAYWALL and current_season_owned:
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
    return jsonify(status="unlocked", seasons=grants), 200


@stripe_bp.get("/checkout/success")
def checkout_success():
    return Response(
        "Payment received. Your next scene will arrive by SMS.",
        mimetype="text/plain",
    )


@stripe_bp.get("/checkout/cancel")
def checkout_cancel():
    return Response(
        "Checkout cancelled. Return to the Adventure Centre to try again.",
        mimetype="text/plain",
    )
