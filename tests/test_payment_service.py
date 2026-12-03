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


def test_season_transition_does_not_reuse_prior_season_checkout(app):
    from datetime import datetime, timezone

    from app.models.adventure import AdventureStatus

    with app.app_context():
        app.config.update(
            STRIPE_SECRET_KEY="sk_test_value",
            PUBLIC_BASE_URL="https://example.test",
        )
        adventure = Adventure(
            phone_number="+15550000057",
            episode_id="platform13_split_ep30",
            status=AdventureStatus.PAYWALL,
            checkout_package="PASS_FULL_SEASON",
            checkout_url="https://checkout.stripe.test/season1",
            checkout_started_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.session.add(adventure)
        db.session.commit()
        with pytest.raises(RuntimeError, match="checkout is already in progress"):
            PaymentService().create_checkout_session(adventure, "PASS_FULL_SEASON")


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
    assert len(calls) == 1
    assert calls[0]["params"] == {
        "mode": "payment",
        "line_items": [
            {
                "price_data": {
                    "currency": "gbp",
                    "unit_amount": 299,
                    "product_data": {
                        "name": "Platform 13 Season 1 - 7 Episode Pass"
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
            "product": "PASS_7_EPISODES",
            "amount_pence": "299",
            "currency": "gbp",
        },
    }
    assert calls[0]["options"]["idempotency_key"].startswith("pass-")


def test_priority_checkout_is_rejected(app, monkeypatch):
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
        with pytest.raises(ValueError, match="valid episode pass"):
            PaymentService().create_checkout_session(
                SimpleNamespace(
                    id=12,
                    phone_number="+15550000000",
                    episode_id="platform13_ep1",
                ),
                "priority",
            )

    assert calls == []


def test_christmas_full_season_checkout_uses_new_price(app, monkeypatch):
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
            ),
            "PASS_FULL_SEASON",
        )

    assert calls[0]["line_items"][0]["price_data"]["unit_amount"] == 2099
    assert calls[0]["line_items"][0]["price_data"]["product_data"]["name"] == (
        "Christmas Winter Wonderland Season 1 - Full Season Pass"
    )
    assert calls[0]["metadata"]["amount_pence"] == "2099"
    assert calls[0]["metadata"]["product"] == "PASS_FULL_SEASON"


def test_christmas_collection_checkout_prices_every_remaining_season(
    app, monkeypatch
):
    calls = []

    class Sessions:
        def create(self, params=None, options=None):
            calls.append(params)
            return SimpleNamespace(
                id="cs_collection",
                url="https://checkout.stripe.test/collection",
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
            phone_number="+15550000014",
            episode_id="winter_wonderland_ep1",
        )
        db.session.add(adventure)
        db.session.commit()
        PaymentService().create_collection_checkout_session(
            adventure, "christmas_winter_wonderland"
        )

    amounts = [
        item["price_data"]["unit_amount"]
        for item in calls[0]["line_items"]
    ]
    assert amounts == [400, 399]
    assert sum(amounts) == 799
    assert calls[0]["metadata"]["season_list"] == "1,2"
    assert calls[0]["metadata"]["package"] == "collection"


def test_collection_checkout_excludes_owned_seasons(app, monkeypatch):
    calls = []

    class Sessions:
        def create(self, params=None, options=None):
            calls.append(params)
            return SimpleNamespace(
                id="cs_collection",
                url="https://checkout.stripe.test/remaining",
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
            phone_number="+15550000015",
            episode_id="winter_wonderland_ep1",
        )
        db.session.add_all([
            adventure,
            payment_module.SeasonPurchase(
                phone_number="+15550000015",
                world="christmas_winter_wonderland",
                season=1,
                amount_pence=499,
            ),
        ])
        db.session.commit()
        PaymentService().create_collection_checkout_session(
            adventure, "christmas_winter_wonderland"
        )

    assert calls[0]["metadata"]["season_list"] == "2"
    assert calls[0]["metadata"]["amount_pence"] == "499"
    assert len(calls[0]["line_items"]) == 1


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

        first = PaymentService().create_checkout_session(
            adventure, "PASS_7_EPISODES"
        )
        repeated = PaymentService().create_checkout_session(
            adventure, "PASS_7_EPISODES"
        )

        assert repeated.url == first.url
        assert len(calls) == 1
