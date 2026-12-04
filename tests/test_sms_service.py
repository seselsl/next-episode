import pytest

import app.services.sms_service as sms_module
from app.services.sms_service import (
    SmsConfigurationError,
    SmsService,
    twilio_client,
)


def test_twilio_client_prefers_api_key_credentials(app, monkeypatch):
    calls = []
    monkeypatch.setattr(sms_module, "Client", lambda *args: calls.append(args) or "client")
    with app.app_context():
        app.config.update(
            TWILIO_ACCOUNT_SID="AC123",
            TWILIO_API_KEY="SK123",
            TWILIO_API_SECRET="secret",
            TWILIO_AUTH_TOKEN="fallback",
        )
        assert twilio_client() == "client"
    assert calls == [("SK123", "secret", "AC123")]


def test_twilio_client_falls_back_to_auth_token(app, monkeypatch):
    calls = []
    monkeypatch.setattr(sms_module, "Client", lambda *args: calls.append(args) or "client")
    with app.app_context():
        app.config.update(
            TWILIO_ACCOUNT_SID="AC123",
            TWILIO_API_KEY=None,
            TWILIO_API_SECRET=None,
            TWILIO_AUTH_TOKEN="auth-token",
        )
        assert twilio_client() == "client"
    assert calls == [("AC123", "auth-token")]


@pytest.mark.parametrize(
    ("config", "message"),
    [
        ({"TWILIO_ACCOUNT_SID": None}, "TWILIO_ACCOUNT_SID"),
        (
            {
                "TWILIO_ACCOUNT_SID": "AC123",
                "TWILIO_API_KEY": None,
                "TWILIO_API_SECRET": None,
                "TWILIO_AUTH_TOKEN": None,
            },
            "Set TWILIO_API_KEY",
        ),
    ],
)
def test_twilio_client_requires_credentials(app, config, message):
    with app.app_context():
        app.config.update(
            TWILIO_ACCOUNT_SID="AC123",
            TWILIO_API_KEY=None,
            TWILIO_API_SECRET=None,
            TWILIO_AUTH_TOKEN=None,
        )
        app.config.update(config)
        with pytest.raises(RuntimeError, match=message):
            twilio_client()


def test_send_sms_uses_api_key_client(app, monkeypatch):
    created = []

    class Messages:
        def create(self, **kwargs):
            created.append(kwargs)
            return type("Message", (), {"sid": "SM123", "status": "queued"})()

    class FakeClient:
        messages = Messages()

    client_args = []
    monkeypatch.setattr(
        sms_module,
        "Client",
        lambda *args: client_args.append(args) or FakeClient(),
    )
    with app.app_context():
        app.config["TWILIO_SMS_TEST_MODE"] = False
        app.config.update(
            TWILIO_ACCOUNT_SID="AC123",
            TWILIO_API_KEY="SK123",
            TWILIO_API_SECRET="secret",
            TWILIO_AUTH_TOKEN=None,
            TWILIO_FROM_NUMBER="+15550000000",
        )
        result = SmsService().send_sms("+15550000001", "Hello")

    assert result.sid == "SM123"
    assert client_args == [("SK123", "secret", "AC123")]
    assert created == [{"body": "Hello", "from_": "+15550000000", "to": "+15550000001"}]


def test_send_sms_uses_messaging_service_sid(app, monkeypatch):
    created = []

    class Messages:
        def create(self, **kwargs):
            created.append(kwargs)
            return type("Message", (), {"sid": "SM123", "status": "queued"})()

    class FakeClient:
        messages = Messages()

    monkeypatch.setattr(sms_module, "Client", lambda *args: FakeClient())
    with app.app_context():
        app.config["TWILIO_SMS_TEST_MODE"] = False
        app.config.update(
            TWILIO_ACCOUNT_SID="AC123",
            TWILIO_API_KEY="SK123",
            TWILIO_API_SECRET="secret",
            TWILIO_AUTH_TOKEN=None,
            TWILIO_FROM_NUMBER=None,
            TWILIO_MESSAGING_SERVICE_SID="MG123",
        )
        SmsService().send_sms("+15550000001", "Hello")

    assert created == [
        {
            "body": "Hello",
            "to": "+15550000001",
            "messaging_service_sid": "MG123",
        }
    ]


def test_send_sms_logs_missing_configuration_without_full_number(app, caplog):
    with app.app_context(), caplog.at_level("ERROR"):
        app.config["TWILIO_SMS_TEST_MODE"] = False
        with pytest.raises(SmsConfigurationError, match="not configured"):
            SmsService().send_sms("+447700900123", "Hello")

    assert "Twilio SMS cannot be sent to destination ending in 0123" in caplog.text
    assert "+447700900123" not in caplog.text


def test_send_sms_persists_initial_delivery_status(app, monkeypatch):
    from app.extensions import db
    from app.models.adventure import SmsDelivery, SmsMessageLog

    class Messages:
        def create(self, **kwargs):
            return type(
                "Message",
                (),
                {
                    "sid": "SM_PERSISTED",
                    "status": "queued",
                    "error_code": None,
                    "error_message": None,
                },
            )()

    class FakeClient:
        messages = Messages()

    monkeypatch.setattr(sms_module, "Client", lambda *args: FakeClient())
    with app.app_context():
        app.config.update(
            TWILIO_SMS_TEST_MODE=False,
            TWILIO_ACCOUNT_SID="AC123",
            TWILIO_API_KEY="SK123",
            TWILIO_API_SECRET="secret",
            TWILIO_FROM_NUMBER="+15550000000",
        )
        SmsService().send_sms("+447700900123", "Hello")
        db.session.commit()
        db.session.remove()

        delivery = SmsDelivery.query.filter_by(
            twilio_sid="SM_PERSISTED"
        ).one()
        assert delivery.status == "queued"
        assert delivery.phone_number == "+447700900123"
        history = SmsMessageLog.query.filter_by(twilio_sid="SM_PERSISTED").one()
        assert history.direction == "outbound"
        assert history.phone_number == "+447700900123"
        assert history.status == "queued"
        assert history.body_length == 5
        assert "body" not in SmsMessageLog.__table__.columns


def test_send_sms_requires_complete_api_key_pair(app):
    with app.app_context():
        app.config.update(
            TWILIO_SMS_TEST_MODE=False,
            TWILIO_ACCOUNT_SID="AC123",
            TWILIO_API_KEY="SK123",
            TWILIO_API_SECRET=None,
            TWILIO_AUTH_TOKEN=None,
            TWILIO_FROM_NUMBER="+15550000000",
        )
        with pytest.raises(SmsConfigurationError):
            SmsService().send_sms("+447700900123", "Hello")


def test_send_sms_logs_twilio_acceptance_and_message_status(app, monkeypatch, caplog):
    class Messages:
        def create(self, **kwargs):
            return type(
                "Message",
                (),
                {
                    "sid": "SM123",
                    "status": "queued",
                    "error_code": None,
                    "error_message": None,
                },
            )()

    class FakeClient:
        messages = Messages()

    monkeypatch.setattr(sms_module, "Client", lambda *args: FakeClient())
    with app.app_context(), caplog.at_level("INFO"):
        app.config["TWILIO_SMS_TEST_MODE"] = False
        app.config.update(
            TWILIO_ACCOUNT_SID="AC123",
            TWILIO_API_KEY="SK123",
            TWILIO_API_SECRET="secret",
            TWILIO_AUTH_TOKEN=None,
            TWILIO_FROM_NUMBER="+15550000000",
        )
        SmsService().send_sms("+447700900123", "Hello")

    assert "Twilio accepted SMS for destination ending in 0123" in caplog.text
    assert "SM123" in caplog.text
    assert "+447700900123" not in caplog.text
