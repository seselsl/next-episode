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
        db.session.commit()

    event = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "payment_status": "paid",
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

    assert response.status_code == 200
    assert response.get_json()["status"] == "unlocked"
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        assert adventure.status == AdventureStatus.ACTIVE
        assert adventure.current_scene_id == "P13-E1-S3"
        assert adventure.purchased is True
        purchase = SeasonPurchase.query.filter_by(
            phone_number="+15550000019",
            world="platform13",
            season=1,
        ).one()
        assert purchase.stripe_session_id is None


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
