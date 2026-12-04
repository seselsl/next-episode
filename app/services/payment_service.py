import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlparse

import stripe
from flask import current_app
from itsdangerous import BadData, URLSafeTimedSerializer

from app.models.adventure import SeasonPurchase
from app.extensions import db
from app.services.episode_pass_service import PRODUCTS, available_pass


PASS_NAMES = {
    "PASS_7_EPISODES": "7 Episode Pass",
    "PASS_30_EPISODES": "30 Episode Pass",
    "PASS_FULL_SEASON": "Full Season Pass",
}
PACKAGE_PRICES = {"standard": 299}
CHRISTMAS_WORLD = "christmas_winter_wonderland"
CHRISTMAS_SEASON_PRICE = 499
COLLECTION_PRICES = {
    "platform13": 999,
    CHRISTMAS_WORLD: 799,
}


def package_price(world, package):
    if world == CHRISTMAS_WORLD:
        if package != "standard":
            raise ValueError(
                "Christmas adventures use the £4.99 whole-season package."
            )
        return CHRISTMAS_SEASON_PRICE
    if package not in PACKAGE_PRICES:
        raise ValueError("package must be 'standard'")
    return PACKAGE_PRICES[package]


def pass_price(product):
    try:
        return PRODUCTS[product][0]
    except KeyError as exc:
        raise ValueError("Choose a valid episode pass") from exc


def available_collection(world):
    from app.services.story_service import StoryService

    seasons = sorted({
        int(episode.get("season", 1))
        for episode in StoryService().list_episodes()
        if episode.get("world") == world
    })
    if not seasons or world not in COLLECTION_PRICES:
        raise ValueError("Collection is not available")
    return seasons


def collection_price(world, seasons):
    available = available_collection(world)
    normalized = sorted(set(int(season) for season in seasons))
    if not normalized or any(season not in available for season in normalized):
        raise ValueError("Collection contains an unavailable season")
    if len(normalized) == 1:
        return package_price(world, "standard")
    full_price = COLLECTION_PRICES[world]
    return round(full_price * len(normalized) / len(available))


def split_collection_price(amount_pence, season_count):
    base, remainder = divmod(amount_pence, season_count)
    return [base + (1 if index < remainder else 0) for index in range(season_count)]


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
        base_url = cls._validated_base_url(base_url)
        return (
            f"{base_url}/purchase/{adventure.id}/"
            f"{cls.create_purchase_token(adventure)}"
        )

    def create_checkout_session(
        self, adventure, product="PASS_7_EPISODES", world=None, season=None
    ):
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
        current_episode = self._current_episode_for_adventure(adventure)
        world = world or episode.get("world", "platform13")
        season = int(season or episode.get("season", 1))
        if (
            world != episode.get("world", "platform13")
            or season != int(episode.get("season", 1))
        ):
            episode = self._episode_for_season(world, season)
        amount_pence = pass_price(product)
        checkout_key = product
        if episode.get("season") != current_episode.get("season"):
            # The checkout_package column holds at most 16 characters.
            context = f"{product}:{world}:{season}".encode("utf-8")
            checkout_key = "S" + hashlib.sha256(context).hexdigest()[:15]
        existing_pass = available_pass(
            adventure.phone_number,
            {"world": world, "season": season},
        )
        if existing_pass is not None:
            raise RuntimeError("An episode pass with available access is active.")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        checkout_started_at = getattr(adventure, "checkout_started_at", None)
        if (
            checkout_started_at
            and checkout_started_at >= now - timedelta(hours=24)
        ):
            if adventure.checkout_package != checkout_key:
                raise RuntimeError(
                    "A different checkout is already in progress."
                )
            if adventure.checkout_url:
                return SimpleNamespace(url=adventure.checkout_url)
        else:
            checkout_started_at = now
            adventure.checkout_package = checkout_key
            adventure.checkout_session_id = None
            adventure.checkout_url = None
            adventure.checkout_started_at = checkout_started_at
            db.session.commit()
        product_name = (
            f"{episode.get('story_title', 'Platform 13')} Season {season} - "
            f"{PASS_NAMES[product]}"
        )
        idempotency_key = (
            f"pass-{adventure.id}-{product}-"
            f"{checkout_started_at.strftime('%Y%m%d%H%M%S%f')}"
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
                        "product": product,
                        "amount_pence": str(amount_pence),
                        "currency": "gbp",
                    },
                },
                options={
                    "idempotency_key": idempotency_key
                },
            )
        except Exception:
            raise
        adventure.checkout_session_id = getattr(session, "id", None)
        adventure.checkout_url = session.url
        db.session.commit()
        return session

    def create_collection_checkout_session(self, adventure, world):
        secret_key = current_app.config.get("STRIPE_SECRET_KEY")
        public_base_url = current_app.config.get("PUBLIC_BASE_URL")
        if not secret_key or not public_base_url:
            raise RuntimeError(
                "Set STRIPE_SECRET_KEY and PUBLIC_BASE_URL to enable checkout."
            )

        available = available_collection(world)
        owned = {
            purchase.season
            for purchase in SeasonPurchase.query.filter_by(
                phone_number=adventure.phone_number,
                world=world,
            ).all()
        }
        seasons = [season for season in available if season not in owned]
        if not seasons:
            raise RuntimeError("All available seasons are already purchased.")
        amount_pence = collection_price(world, seasons)
        allocations = split_collection_price(amount_pence, len(seasons))
        base_url = self._validated_base_url(public_base_url)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        if (
            adventure.checkout_started_at
            and adventure.checkout_started_at >= now - timedelta(hours=24)
        ):
            if adventure.checkout_package != "collection":
                raise RuntimeError(
                    f"A {adventure.checkout_package} checkout is already in progress."
                )
            if adventure.checkout_url:
                return SimpleNamespace(url=adventure.checkout_url)
            raise RuntimeError("A collection checkout is already being prepared.")
        adventure.checkout_package = "collection"
        adventure.checkout_session_id = None
        adventure.checkout_url = None
        adventure.checkout_started_at = now
        db.session.commit()

        story_title = (
            "Christmas Mystery" if world == CHRISTMAS_WORLD else "Platform 13"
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
                                "unit_amount": allocated_amount,
                                "product_data": {
                                    "name": (
                                        f"{story_title} Season {season} "
                                        "- Collection Pass"
                                    )
                                },
                            },
                            "quantity": 1,
                        }
                        for season, allocated_amount in zip(
                            seasons, allocations
                        )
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
                        "season_list": ",".join(map(str, seasons)),
                        "package": "collection",
                        "bundle_id": f"{world}-collection",
                        "amount_pence": str(amount_pence),
                        "currency": "gbp",
                    },
                },
                options={
                    "idempotency_key": (
                        f"{world}-collection-"
                        f"{'-'.join(map(str, seasons))}-adventure-{adventure.id}"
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
    def _validated_base_url(public_base_url):
        base_url = public_base_url.strip().rstrip("/")
        if "://" not in base_url:
            base_url = f"https://{base_url}"
        parsed_url = urlparse(base_url)
        if parsed_url.scheme != "https" or not parsed_url.netloc:
            raise RuntimeError("PUBLIC_BASE_URL must be a valid HTTPS URL.")
        return base_url

    @staticmethod
    def _episode_for_adventure(adventure):
        from app.services.adventure_service import AdventureService

        return AdventureService().purchase_episode(adventure)

    @staticmethod
    def _current_episode_for_adventure(adventure):
        from app.services.story_service import StoryService

        return StoryService().load_episode(adventure.episode_id)

    @staticmethod
    def _episode_for_season(world, season):
        from app.services.story_service import StoryService

        episodes = StoryService().list_season_episodes(world, season)
        if not episodes:
            raise ValueError(f"No episodes are available for Season {season}")
        return episodes[0]
