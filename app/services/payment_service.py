from urllib.parse import urlparse

import stripe
from flask import current_app


class PaymentService:
    def create_checkout_session(self, adventure):
        secret_key = current_app.config.get("STRIPE_SECRET_KEY")
        price_id = current_app.config.get("STRIPE_PRICE_ID")
        public_base_url = current_app.config.get("PUBLIC_BASE_URL")
        if not secret_key or not price_id or not public_base_url:
            raise RuntimeError(
                "Set STRIPE_SECRET_KEY, STRIPE_PRICE_ID, and PUBLIC_BASE_URL to enable checkout."
            )

        base_url = public_base_url.strip().rstrip("/")
        if "://" not in base_url:
            base_url = f"https://{base_url}"
        parsed_url = urlparse(base_url)
        if parsed_url.scheme != "https" or not parsed_url.netloc:
            raise RuntimeError("PUBLIC_BASE_URL must be a valid HTTPS URL.")

        client = stripe.StripeClient(secret_key)
        return client.v1.checkout.sessions.create(
            params={
                "mode": "payment",
                "line_items": [{"price": price_id, "quantity": 1}],
                "success_url": (
                    f"{base_url}/stripe/checkout/success"
                    "?session_id={CHECKOUT_SESSION_ID}"
                ),
                "cancel_url": f"{base_url}/stripe/checkout/cancel",
                "client_reference_id": str(adventure.id),
                "metadata": {"adventure_id": str(adventure.id)},
            },
            options={
                "idempotency_key": f"platform13-episode1-adventure-{adventure.id}"
            },
        )
