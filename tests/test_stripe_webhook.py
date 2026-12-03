from datetime import datetime, timedelta, timezone

import pytest

from app.extensions import db
from app.models.adventure import (
    Adventure,
    AdventureStatus,
    EpisodePass,
    SeasonPurchase,
)


@pytest.mark.parametrize(
    ("product", "amount", "remaining"),
    [
        ("PASS_7_EPISODES", "299", 6),
        ("PASS_30_EPISODES", "899", 29),
        ("PASS_FULL_SEASON", "2099", None),
    ],
)
def test_episode_pass_webhook_creates_entitlement_and_charges_delivery(
    client, app, monkeypatch, product, amount, remaining
):
    app.config["STRIPE_WEBHOOK_SECRET"] = "whsec_test"
    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000049", "sms_consent": True},
    )
    adventure_id = start.get_json()["id"]
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.status = AdventureStatus.PAYWALL
        adventure.episode_available_at = (
            datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=2)
        )
        db.session.commit()

    event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": f"cs_{product}",
                "payment_intent": f"pi_{product}",
                "payment_status": "paid",
                "metadata": {
                    "adventure_id": str(adventure_id),
                    "phone_number": "+15550000049",
                    "world": "platform13",
                    "season": "1",
                    "product": product,
                    "amount_pence": amount,
                    "currency": "gbp",
                },
            }
        },
    }
    monkeypatch.setattr(
        "app.webhooks.stripe.stripe.Webhook.construct_event",
        lambda payload, signature, secret: event,
    )

    response = client.post(
        "/stripe/webhook",
        data=b"signed payload",
        headers={"Stripe-Signature": "test-signature"},
    )
    retry = client.post(
        "/stripe/webhook",
        data=b"signed payload",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.status_code == 200
    assert response.get_json()["product"] == product
    assert retry.status_code == 200
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        purchase = EpisodePass.query.filter_by(
            stripe_session_id=f"cs_{product}"
        ).one()
        assert adventure.episode_id == "platform13_split_ep2"
        assert purchase.remaining == remaining
        assert EpisodePass.query.count() == 1


def test_paid_episode_pass_unlocks_next_episode(client, app, monkeypatch):
    app.config["STRIPE_WEBHOOK_SECRET"] = "whsec_test"
    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000019", "sms_consent": True},
    )
    adventure_id = start.get_json()["id"]
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.current_scene_id = "P13-E1-S1"
        adventure.status = AdventureStatus.PAYWALL
        adventure.episode_available_at = (
            datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=2)
        )
        db.session.commit()

    event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_test_123",
                "payment_intent": "pi_test_123",
                "payment_status": "paid",
                "metadata": {
                    "adventure_id": str(adventure_id),
                    "phone_number": "+15550000019",
                    "world": "platform13",
                    "season": "1",
                    "product": "PASS_7_EPISODES",
                    "amount_pence": "299",
                    "currency": "gbp",
                },
            }
        },
    }
    monkeypatch.setattr(
        "app.webhooks.stripe.stripe.Webhook.construct_event",
        lambda payload, signature, secret: event,
    )

    response = client.post(
        "/stripe/webhook",
        data=b"signed payload",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.status_code == 200
    assert response.get_json()["status"] == "unlocked"
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        assert adventure.status == AdventureStatus.ACTIVE
        assert adventure.current_scene_id == "P13-E1-S2"
        assert adventure.purchased is True
        purchase = EpisodePass.query.filter_by(
            phone_number="+15550000019",
            world="platform13",
        ).one()
        assert purchase.product == "PASS_7_EPISODES"
        assert purchase.amount_pence == 299
        assert purchase.stripe_session_id == "cs_test_123"
        assert purchase.remaining == 6


def test_christmas_full_season_pass_webhook_uses_new_price(client, app, monkeypatch):
    app.config["STRIPE_WEBHOOK_SECRET"] = "whsec_test"
    start = client.post(
        "/api/adventures/start",
        json={
            "phone_number": "+15550000031",
            "sms_consent": True,
            "episode_id": "winter_wonderland_ep1",
        },
    )
    adventure_id = start.get_json()["id"]
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.current_scene_id = "CWW-E1-S2"
        adventure.status = AdventureStatus.PAYWALL
        adventure.episode_available_at = (
            datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=2)
        )
        db.session.commit()

    event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_christmas_123",
                "payment_intent": "pi_christmas_123",
                "payment_status": "paid",
                "metadata": {
                    "adventure_id": str(adventure_id),
                    "phone_number": "+15550000031",
                    "world": "christmas_winter_wonderland",
                    "season": "1",
                    "product": "PASS_FULL_SEASON",
                    "amount_pence": "2099",
                    "currency": "gbp",
                },
            }
        },
    }
    monkeypatch.setattr(
        "app.webhooks.stripe.stripe.Webhook.construct_event",
        lambda payload, signature, secret: event,
    )

    response = client.post(
        "/stripe/webhook",
        data=b"signed payload",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.status_code == 200
    assert response.get_json()["status"] == "unlocked"
    with app.app_context():
        purchase = EpisodePass.query.filter_by(
            phone_number="+15550000031",
            world="christmas_winter_wonderland",
        ).one()
        assert purchase.amount_pence == 2099
        assert purchase.product == "PASS_FULL_SEASON"
        assert purchase.remaining is None


def test_collection_webhook_grants_every_season_once(client, app, monkeypatch):
    app.config["STRIPE_WEBHOOK_SECRET"] = "whsec_test"
    start = client.post(
        "/api/adventures/start",
        json={
            "phone_number": "+15550000032",
            "sms_consent": True,
            "episode_id": "winter_wonderland_ep1",
        },
    )
    adventure_id = start.get_json()["id"]
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.status = AdventureStatus.PAYWALL
        db.session.commit()

    event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_collection_123",
                "payment_intent": "pi_collection_123",
                "payment_status": "paid",
                "metadata": {
                    "adventure_id": str(adventure_id),
                    "phone_number": "+15550000032",
                    "world": "christmas_winter_wonderland",
                    "season_list": "1,2",
                    "bundle_id": "christmas_winter_wonderland-collection",
                    "package": "collection",
                    "amount_pence": "799",
                    "currency": "gbp",
                },
            }
        },
    }
    monkeypatch.setattr(
        "app.webhooks.stripe.stripe.Webhook.construct_event",
        lambda payload, signature, secret: event,
    )

    first = client.post(
        "/stripe/webhook",
        data=b"signed payload",
        headers={"Stripe-Signature": "test-signature"},
    )
    second = client.post(
        "/stripe/webhook",
        data=b"signed payload",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert first.status_code == 200
    assert first.get_json()["seasons"] == [1, 2]
    assert second.get_json()["status"] == "already_processed"
    with app.app_context():
        purchases = SeasonPurchase.query.filter_by(
            phone_number="+15550000032",
            world="christmas_winter_wonderland",
        ).order_by(SeasonPurchase.season).all()
        assert [purchase.season for purchase in purchases] == [1, 2]
        assert sum(purchase.amount_pence for purchase in purchases) == 799
        assert purchases[0].stripe_session_id == "cs_collection_123:1"
        assert purchases[1].stripe_session_id == "cs_collection_123:2"


def test_webhook_grants_catalogue_season_different_from_adventure(
    client, app, monkeypatch
):
    app.config["STRIPE_WEBHOOK_SECRET"] = "whsec_test"
    start = client.post(
        "/api/adventures/start",
        json={
            "phone_number": "+15550000034",
            "sms_consent": True,
            "episode_id": "platform13_ep1",
        },
    )
    adventure_id = start.get_json()["id"]
    event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_christmas_two",
                "payment_intent": "pi_christmas_two",
                "payment_status": "paid",
                "metadata": {
                    "adventure_id": str(adventure_id),
                    "phone_number": "+15550000034",
                    "world": "christmas_winter_wonderland",
                    "season": "2",
                        "product": "PASS_FULL_SEASON",
                        "amount_pence": "2099",
                    "currency": "gbp",
                },
            }
        },
    }
    monkeypatch.setattr(
        "app.webhooks.stripe.stripe.Webhook.construct_event",
        lambda payload, signature, secret: event,
    )

    response = client.post(
        "/stripe/webhook",
        data=b"signed payload",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.status_code == 200
    with app.app_context():
        purchase = EpisodePass.query.filter_by(
            phone_number="+15550000034",
            world="christmas_winter_wonderland",
        ).one()
        assert purchase.season == 2
        assert purchase.amount_pence == 2099
        assert EpisodePass.query.filter_by(
            phone_number="+15550000034",
            world="platform13",
        ).count() == 0


def test_unpaid_checkout_does_not_unlock(client, app, monkeypatch):
    app.config["STRIPE_WEBHOOK_SECRET"] = "whsec_test"
    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000020", "sms_consent": True},
    )
    adventure_id = start.get_json()["id"]
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.current_scene_id = "P13-E1-S2"
        adventure.status = AdventureStatus.PAYWALL
        adventure.episode_available_at = (
            datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=2)
        )
        db.session.commit()

    event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "payment_status": "unpaid",
                "metadata": {"adventure_id": str(adventure_id)},
            }
        },
    }
    monkeypatch.setattr(
        "app.webhooks.stripe.stripe.Webhook.construct_event",
        lambda payload, signature, secret: event,
    )
    response = client.post(
        "/stripe/webhook",
        data=b"signed payload",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.get_json()["status"] == "payment_pending"
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        assert adventure.status == AdventureStatus.PAYWALL


def test_duplicate_webhook_recovers_paywall_transition(client, app, monkeypatch):
    app.config["STRIPE_WEBHOOK_SECRET"] = "whsec_test"
    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000028", "sms_consent": True},
    )
    adventure_id = start.get_json()["id"]
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.status = AdventureStatus.PAYWALL
        adventure.episode_available_at = (
            datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=2)
        )
        adventure.purchased = True
        db.session.add(
            EpisodePass(
                phone_number=adventure.phone_number,
                world="platform13",
                season=None,
                product="PASS_7_EPISODES",
                remaining=7,
                amount_pence=299,
                stripe_session_id="cs_existing",
                stripe_payment_id="pi_existing",
            )
        )
        db.session.commit()

    event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_existing",
                "payment_intent": "pi_existing",
                "payment_status": "paid",
                "metadata": {
                    "adventure_id": str(adventure_id),
                    "phone_number": "+15550000028",
                    "world": "platform13",
                    "season": "1",
                    "product": "PASS_7_EPISODES",
                    "amount_pence": "299",
                    "currency": "gbp",
                },
            }
        },
    }
    monkeypatch.setattr(
        "app.webhooks.stripe.stripe.Webhook.construct_event",
        lambda payload, signature, secret: event,
    )

    response = client.post(
        "/stripe/webhook",
        data=b"signed payload",
        headers={"Stripe-Signature": "test-signature"},
    )

    assert response.get_json()["status"] == "unlocked"
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        assert adventure.episode_id == "platform13_split_ep2"
        assert adventure.status == AdventureStatus.ACTIVE
