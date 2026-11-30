from datetime import datetime, timedelta, timezone

from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus, SeasonPurchase


def test_paid_checkout_unlocks_next_scene(client, app, monkeypatch):
    app.config["STRIPE_WEBHOOK_SECRET"] = "whsec_test"
    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000019", "sms_consent": True},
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
                "id": "cs_test_123",
                "payment_intent": "pi_test_123",
                "payment_status": "paid",
                "metadata": {
                    "adventure_id": str(adventure_id),
                    "package": "standard",
                    "amount_pence": "199",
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
        assert adventure.current_scene_id == "P13-E2-S1"
        assert adventure.purchased is True
        purchase = SeasonPurchase.query.filter_by(
            phone_number="+15550000019",
            world="platform13",
            season=1,
        ).one()
        assert purchase.package == "standard"
        assert purchase.amount_pence == 199
        assert purchase.stripe_session_id == "cs_test_123"


def test_christmas_checkout_webhook_records_499_pence(client, app, monkeypatch):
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
                    "package": "standard",
                    "amount_pence": "499",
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
        purchase = SeasonPurchase.query.filter_by(
            phone_number="+15550000031",
            world="christmas_winter_wonderland",
            season=1,
        ).one()
        assert purchase.amount_pence == 499
        assert purchase.package == "standard"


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
            SeasonPurchase(
                phone_number=adventure.phone_number,
                world="platform13",
                season=1,
                package="standard",
                amount_pence=199,
                currency="gbp",
                stripe_session_id="cs_existing",
            )
        )
        db.session.commit()

    event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_existing",
                "payment_status": "paid",
                "metadata": {
                    "adventure_id": str(adventure_id),
                    "package": "standard",
                    "amount_pence": "199",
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

    assert response.get_json()["status"] == "already_processed"
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        assert adventure.episode_id == "platform13_ep2"
        assert adventure.status == AdventureStatus.ACTIVE
