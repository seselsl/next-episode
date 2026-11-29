import os

import pytest
from flask import Flask

from config import Config
from app.services.sms_service import SmsService


def test_send_sms_to_configured_test_number():
    if os.getenv("RUN_TWILIO_SMS_INTEGRATION") != "1":
        pytest.skip("Set RUN_TWILIO_SMS_INTEGRATION=1 to send a real SMS")
    if not Config.TWILIO_TEST_TO_NUMBER:
        pytest.fail("Set TWILIO_TEST_TO_NUMBER in .env before running this test")

    app = Flask("twilio_sms_integration")
    app.config.from_object(Config)

    with app.app_context():
        message = SmsService().send_sms(
            Config.TWILIO_TEST_TO_NUMBER,
            "Next Episode Twilio integration test. You can ignore this message.",
        )

    assert message is not None
    assert message.sid
