from types import SimpleNamespace

import pytest

import app.services.payment_service as payment_module
from app.services.payment_service import PaymentService
from app.models.adventure import Adventure
from app.extensions import db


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
                        "product_data": {
                            "name": (
                                "Platform 13 Season 1 - "
                                "Standard Traveller"
                            )
                        },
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
                "package": "standard",
                "amount_pence": "199",
                "currency": "gbp",
            },
        },
        "options": {
            "idempotency_key": (
                "platform13-season-1-standard-adventure-12"
            )
        },
    }]


def test_priority_checkout_uses_399_pence(app, monkeypatch):
    calls = []

    class Sessions:
        def create(self, params=None, options=None):
            calls.append(params)
            return SimpleNamespace(url="https://checkout.stripe.test/priority")

    class Checkout:
        sessions = Sessions()

    class V1:
        checkout = Checkout()

    class FakeStripeClient:
        v1 = V1()

    monkeypatch.setattr(
        payment_module.stripe,
        "StripeClient",
        lambda key: FakeStripeClient(),
    )
    with app.app_context():
        app.config.update(
            STRIPE_SECRET_KEY="sk_test_value",
            PUBLIC_BASE_URL="https://mockmate.org.uk",
        )
        PaymentService().create_checkout_session(
            SimpleNamespace(
                id=12,
                phone_number="+15550000000",
                episode_id="platform13_ep1",
            ),
            "priority",
        )

    assert calls[0]["line_items"][0]["price_data"]["unit_amount"] == 399
    assert calls[0]["metadata"]["package"] == "priority"


def test_christmas_checkout_uses_499_pence_for_whole_season(app, monkeypatch):
    calls = []

    class Sessions:
        def create(self, params=None, options=None):
            calls.append(params)
            return SimpleNamespace(url="https://checkout.stripe.test/christmas")

    class Checkout:
        sessions = Sessions()

    class V1:
        checkout = Checkout()

    class FakeStripeClient:
        v1 = V1()

    monkeypatch.setattr(
        payment_module.stripe,
        "StripeClient",
        lambda key: FakeStripeClient(),
    )
    with app.app_context():
        app.config.update(
            STRIPE_SECRET_KEY="sk_test_value",
            PUBLIC_BASE_URL="https://mockmate.org.uk",
        )
        PaymentService().create_checkout_session(
            SimpleNamespace(
                id=13,
                phone_number="+15550000013",
                episode_id="winter_wonderland_ep1",
            )
        )

    assert calls[0]["line_items"][0]["price_data"]["unit_amount"] == 499
    assert calls[0]["line_items"][0]["price_data"]["product_data"]["name"] == (
        "Christmas Winter Wonderland Season 1 - Whole-Season Pass"
    )
    assert calls[0]["metadata"]["amount_pence"] == "499"


def test_pending_checkout_reuses_link_and_blocks_other_package(app, monkeypatch):
    calls = []

    class Sessions:
        def create(self, params=None, options=None):
            calls.append(params)
            return SimpleNamespace(
                id="cs_pending",
                url="https://checkout.stripe.test/pending",
            )

    class Checkout:
        sessions = Sessions()

    class V1:
        checkout = Checkout()

    class FakeStripeClient:
        v1 = V1()

    monkeypatch.setattr(
        payment_module.stripe,
        "StripeClient",
        lambda key: FakeStripeClient(),
    )
    with app.app_context():
        app.config.update(
            STRIPE_SECRET_KEY="sk_test_value",
            PUBLIC_BASE_URL="https://mockmate.org.uk",
        )
        adventure = Adventure(
            phone_number="+15550000040",
            episode_id="platform13_ep1",
        )
        db.session.add(adventure)
        db.session.commit()

        first = PaymentService().create_checkout_session(adventure, "standard")
        repeated = PaymentService().create_checkout_session(
            adventure, "standard"
        )

        assert repeated.url == first.url
        with pytest.raises(RuntimeError, match="already in progress"):
            PaymentService().create_checkout_session(adventure, "priority")
        assert len(calls) == 1
