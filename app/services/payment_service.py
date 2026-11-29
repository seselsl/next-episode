from urllib.parse import urlparse

import stripe
from flask import current_app


SEASON_PRICE_PENCE = 199


class PaymentService:
    def create_checkout_session(self, adventure):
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
        client = stripe.StripeClient(secret_key)
        return client.v1.checkout.sessions.create(
            params={
                "mode": "payment",
                "line_items": [
                    {
                        "price_data": {
                            "currency": "gbp",
                            "unit_amount": SEASON_PRICE_PENCE,
                            "product_data": {
                                "name": f"Platform 13 Season {season}"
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
                },
            },
            options={
                "idempotency_key": (
                    f"platform13-season-{season}-adventure-{adventure.id}"
                )
            },
        )

    @staticmethod
    def _episode_for_adventure(adventure):
        from app.services.story_service import StoryService

        return StoryService().load_episode(adventure.episode_id)
