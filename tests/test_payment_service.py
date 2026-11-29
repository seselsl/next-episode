from types import SimpleNamespace

import pytest

import app.services.payment_service as payment_module
from app.services.payment_service import PaymentService


def test_checkout_requires_configuration(app):
    with app.app_context():
        app.config.update(
            STRIPE_SECRET_KEY=None,
            PUBLIC_BASE_URL=None,
        )
        with pytest.raises(RuntimeError, match="STRIPE_SECRET_KEY"):
            PaymentService().create_checkout_session(
                SimpleNamespace(
                    id=12,
                    phone_number="+15550000000",
                    episode_id="platform13_ep1",
                )
            )


def test_checkout_uses_configured_price_and_public_urls(app, monkeypatch):
    calls = []

    class Sessions:
        def create(self, params=None, options=None):
            calls.append({"params": params, "options": options})
            return SimpleNamespace(url="https://checkout.stripe.test/session")

    class Checkout:
        sessions = Sessions()

    class V1:
        checkout = Checkout()

    class FakeStripeClient:
        v1 = V1()

    client_keys = []
    monkeypatch.setattr(
        payment_module.stripe,
        "StripeClient",
        lambda key: client_keys.append(key) or FakeStripeClient(),
    )
    with app.app_context():
        app.config.update(
            STRIPE_SECRET_KEY="sk_test_value",
            PUBLIC_BASE_URL="www.mockmate.org.uk",
        )
        session = PaymentService().create_checkout_session(
            SimpleNamespace(
                id=12,
                phone_number="+15550000000",
                episode_id="platform13_ep1",
            )
        )

    assert session.url == "https://checkout.stripe.test/session"
    assert client_keys == ["sk_test_value"]
    assert calls == [{
        "params": {
            "mode": "payment",
            "line_items": [
                {
                    "price_data": {
                        "currency": "gbp",
                        "unit_amount": 199,
                        "product_data": {"name": "Platform 13 Season 1"},
                    },
                    "quantity": 1,
                }
            ],
            "success_url": (
                "https://www.mockmate.org.uk/stripe/checkout/success"
                "?session_id={CHECKOUT_SESSION_ID}"
            ),
            "cancel_url": "https://www.mockmate.org.uk/stripe/checkout/cancel",
            "client_reference_id": "12",
            "metadata": {
                "adventure_id": "12",
                "phone_number": "+15550000000",
                "world": "platform13",
                "season": "1",
            },
        },
        "options": {"idempotency_key": "platform13-season-1-adventure-12"},
    }]
