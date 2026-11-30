from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlparse

import stripe
from flask import current_app
from itsdangerous import BadData, URLSafeTimedSerializer

from app.models.adventure import SeasonPurchase
from app.extensions import db


PACKAGE_PRICES = {
    "standard": 199,
    "priority": 399,
}
CHRISTMAS_WORLD = "christmas_winter_wonderland"
CHRISTMAS_SEASON_PRICE = 499


def package_price(world, package):
    if world == CHRISTMAS_WORLD:
        if package != "standard":
            raise ValueError(
                "Christmas adventures use the £4.99 whole-season package."
            )
        return CHRISTMAS_SEASON_PRICE
    if package not in PACKAGE_PRICES:
        raise ValueError("package must be 'standard' or 'priority'")
    return PACKAGE_PRICES[package]


class PaymentService:
    @staticmethod
    def create_purchase_token(adventure):
        serializer = URLSafeTimedSerializer(
            current_app.config["SECRET_KEY"],
            salt="next-episode-season-purchase",
        )
        return serializer.dumps(adventure.id)

    @staticmethod
    def validate_purchase_token(adventure_id, token, max_age=604800):
        serializer = URLSafeTimedSerializer(
            current_app.config["SECRET_KEY"],
            salt="next-episode-season-purchase",
        )
        try:
            return serializer.loads(token, max_age=max_age) == adventure_id
        except BadData:
            return False

    @classmethod
    def purchase_url(cls, adventure):
        base_url = current_app.config.get("PUBLIC_BASE_URL")
        if not base_url:
            raise RuntimeError("Set PUBLIC_BASE_URL to enable checkout.")
        base_url = base_url.strip().rstrip("/")
        if "://" not in base_url:
            base_url = f"https://{base_url}"
        return (
            f"{base_url}/purchase/{adventure.id}/"
            f"{cls.create_purchase_token(adventure)}"
        )

    def create_checkout_session(self, adventure, package="standard"):
        secret_key = current_app.config.get("STRIPE_SECRET_KEY")
        public_base_url = current_app.config.get("PUBLIC_BASE_URL")
        if not secret_key or not public_base_url:
            raise RuntimeError(
                "Set STRIPE_SECRET_KEY and PUBLIC_BASE_URL to enable checkout."
            )

        base_url = public_base_url.strip().rstrip("/")
        if "://" not in base_url:
            base_url = f"https://{base_url}"
        parsed_url = urlparse(base_url)
        if parsed_url.scheme != "https" or not parsed_url.netloc:
            raise RuntimeError("PUBLIC_BASE_URL must be a valid HTTPS URL.")

        episode = self._episode_for_adventure(adventure)
        world = episode.get("world", "platform13")
        season = int(episode.get("season", 1))
        amount_pence = package_price(world, package)
        if SeasonPurchase.query.filter_by(
            phone_number=adventure.phone_number,
            world=world,
            season=season,
        ).first():
            raise RuntimeError("This season is already purchased.")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        checkout_started_at = getattr(adventure, "checkout_started_at", None)
        if (
            checkout_started_at
            and checkout_started_at >= now - timedelta(hours=24)
        ):
            if adventure.checkout_package != package:
                raise RuntimeError(
                    f"A {adventure.checkout_package} checkout is already in progress."
                )
            if adventure.checkout_url:
                return SimpleNamespace(url=adventure.checkout_url)
            raise RuntimeError("A checkout is already being prepared.")
        adventure.checkout_package = package
        adventure.checkout_session_id = None
        adventure.checkout_url = None
        adventure.checkout_started_at = now
        db.session.commit()
        product_name = (
            f"{episode.get('story_title', 'Platform 13')} "
            f"Season {season} - "
            + (
                "Whole-Season Pass"
                if world == CHRISTMAS_WORLD
                else f"{package.title()} Traveller"
            )
        )
        client = stripe.StripeClient(secret_key)
        try:
            session = client.v1.checkout.sessions.create(
                params={
                    "mode": "payment",
                    "line_items": [
                        {
                            "price_data": {
                                "currency": "gbp",
                                "unit_amount": amount_pence,
                                "product_data": {
                                    "name": product_name
                                },
                            },
                            "quantity": 1,
                        }
                    ],
                    "success_url": (
                        f"{base_url}/stripe/checkout/success"
                        "?session_id={CHECKOUT_SESSION_ID}"
                    ),
                    "cancel_url": f"{base_url}/stripe/checkout/cancel",
                    "client_reference_id": str(adventure.id),
                    "metadata": {
                        "adventure_id": str(adventure.id),
                        "phone_number": adventure.phone_number,
                        "world": world,
                        "season": str(season),
                        "package": package,
                        "amount_pence": str(amount_pence),
                        "currency": "gbp",
                    },
                },
                options={
                    "idempotency_key": (
                        f"{world}-season-{season}-{package}-"
                        f"adventure-{adventure.id}"
                    )
                },
            )
        except Exception:
            adventure.checkout_package = None
            adventure.checkout_started_at = None
            db.session.commit()
            raise
        adventure.checkout_session_id = getattr(session, "id", None)
        adventure.checkout_url = session.url
        db.session.commit()
        return session

    @staticmethod
    def _episode_for_adventure(adventure):
        from app.services.story_service import StoryService

        return StoryService().load_episode(adventure.episode_id)
