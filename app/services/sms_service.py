from flask import current_app
from twilio.base.exceptions import TwilioRestException
from twilio.rest import Client

from app.services.question_service import QuestionService


class SmsConfigurationError(RuntimeError):
    pass


def twilio_client():
    account_sid = current_app.config.get("TWILIO_ACCOUNT_SID")
    api_key = current_app.config.get("TWILIO_API_KEY")
    api_secret = current_app.config.get("TWILIO_API_SECRET")
    auth_token = current_app.config.get("TWILIO_AUTH_TOKEN")

    if not account_sid:
        raise RuntimeError("TWILIO_ACCOUNT_SID is not configured.")
    if api_key and api_secret:
        return Client(api_key, api_secret, account_sid)
    if auth_token:
        return Client(account_sid, auth_token)
    raise RuntimeError("Set TWILIO_API_KEY + TWILIO_API_SECRET, or TWILIO_AUTH_TOKEN.")


class SmsService:
    MAX_SMS_CHARACTERS = 1600
    REMINDER_INTRO = (
        "The train is still waiting, and the mystery remains unsolved.\n\n"
        "Your next clue is ready whenever you are. Come back and help us "
        "crack the case!"
    )

    def send_sms(self, to_number, body):
        if current_app.config.get("TWILIO_SMS_TEST_MODE"):
            from types import SimpleNamespace

            current_app.logger.info(
                "Twilio SMS simulated in test mode for destination %s",
                self.destination_hint(to_number),
            )
            return SimpleNamespace(
                sid="SM_TEST",
                status="queued",
                error_code=None,
                error_message=None,
            )
        account_sid = current_app.config.get("TWILIO_ACCOUNT_SID")
        api_key = current_app.config.get("TWILIO_API_KEY")
        api_secret = current_app.config.get("TWILIO_API_SECRET")
        auth_token = current_app.config.get("TWILIO_AUTH_TOKEN")
        from_number = current_app.config.get("TWILIO_FROM_NUMBER")
        messaging_service_sid = current_app.config.get(
            "TWILIO_MESSAGING_SERVICE_SID"
        )
        missing = []
        if not account_sid:
            missing.append("TWILIO_ACCOUNT_SID")
        has_valid_credentials = bool(auth_token or (api_key and api_secret))
        if not has_valid_credentials:
            missing.append("TWILIO_API_KEY + TWILIO_API_SECRET, or TWILIO_AUTH_TOKEN")
        if not from_number and not messaging_service_sid:
            missing.append("TWILIO_FROM_NUMBER or TWILIO_MESSAGING_SERVICE_SID")
        if missing:
            current_app.logger.error(
                "Twilio SMS cannot be sent to destination %s: missing configuration (%s)",
                self.destination_hint(to_number),
                ", ".join(missing),
            )
            raise SmsConfigurationError(
                "Twilio SMS is not configured: " + ", ".join(missing)
            )

        sender_type = "Messaging Service" if messaging_service_sid else "From number"
        current_app.logger.info(
            "Sending Twilio SMS to destination %s via %s (body length=%s)",
            self.destination_hint(to_number),
            sender_type,
            len(body),
        )
        client = twilio_client()
        message_args = {"body": body, "to": to_number}
        if messaging_service_sid:
            message_args["messaging_service_sid"] = messaging_service_sid
        else:
            message_args["from_"] = from_number
        status_callback_url = current_app.config.get("TWILIO_STATUS_CALLBACK_URL")
        if status_callback_url:
            message_args["status_callback"] = status_callback_url
        try:
            message = client.messages.create(**message_args)
        except TwilioRestException as exc:
            current_app.logger.error(
                "Twilio rejected SMS for destination %s "
                "(code=%s, status=%s, message=%s, more_info=%s)",
                self.destination_hint(to_number),
                exc.code,
                exc.status,
                exc.msg,
                exc.uri,
            )
            raise
        except Exception:
            current_app.logger.exception(
                "Unexpected Twilio SMS failure for destination %s",
                self.destination_hint(to_number),
            )
            raise
        current_app.logger.info(
            "Twilio accepted SMS for destination %s "
            "(sid=%s, status=%s, error_code=%s, error_message=%s)",
            self.destination_hint(to_number),
            message.sid,
            message.status,
            getattr(message, "error_code", None),
            getattr(message, "error_message", None),
        )
        self._record_delivery(message, to_number, len(body))
        return message

    @staticmethod
    def _record_delivery(message, to_number, body_length):
        from app.extensions import db
        from app.models.adventure import SmsDelivery, SmsMessageLog

        delivery = SmsDelivery(
            twilio_sid=message.sid,
            phone_number=to_number,
            status=message.status,
            error_code=getattr(message, "error_code", None),
            error_message=getattr(message, "error_message", None),
        )
        db.session.add(delivery)
        db.session.add(
            SmsMessageLog(
                direction="outbound",
                phone_number=to_number,
                twilio_sid=message.sid,
                status=message.status,
                body_length=body_length,
            )
        )
        db.session.flush()

    @staticmethod
    def destination_hint(phone_number):
        value = str(phone_number or "")
        return f"ending in {value[-4:]}" if len(value) >= 4 else "unknown"

    def send_scene(self, phone_number, scene, question=None):
        messages = self.format_scene_messages(scene, question)
        for index, message in enumerate(messages):
            try:
                delivery = self.send_sms(phone_number, message)
            except Exception:
                if index:
                    current_app.logger.exception(
                        "Scene SMS failed after %s of %s parts were sent to %s; "
                        "retrying may resend earlier parts",
                        index,
                        len(messages),
                        self.destination_hint(phone_number),
                    )
                raise
        return delivery

    def send_transition(self, phone_number, on_success, next_scene, question=None):
        message = self.format_transition(on_success, next_scene, question)
        return self.send_sms(phone_number, message)

    def send_hint_retry(self, phone_number, question, hint, story_message=None):
        message = self.format_hint_retry(question, hint, story_message)
        return self.send_sms(phone_number, message)

    def send_question_only(self, phone_number, question):
        message = self.format_question_reminder(question)
        return self.send_sms(phone_number, message)

    @staticmethod
    def format_transition(on_success, next_scene, question=None):
        return f"{on_success}\n\n{SmsService.format_scene(next_scene, question)}"

    @staticmethod
    def format_hint_retry(question, hint, story_message=None):
        prefix = f"{story_message}\n\n" if story_message else ""
        return f"{prefix}Hint: {hint}\n\n{SmsService.format_question(question)}"

    @staticmethod
    def format_question_reminder(question):
        return f"{SmsService.REMINDER_INTRO}\n\n{SmsService.format_question(question)}"

    @staticmethod
    def format_answer_reveal(question, on_success):
        correct_key = question["correct"]
        correct_text = question["options"][correct_key]
        return f"Correct answer: {correct_key}) {correct_text}\n\n{on_success}"

    @staticmethod
    def format_wrong_completion(scene, question):
        return (
            f"{scene['on_failure']}\n\nHint: {question['hint']}\n\n"
            + SmsService.format_answer_reveal(question, scene["on_wrong_complete"])
        )

    @staticmethod
    def format_question(question):
        lines = [question["question"]]
        lines.extend(
            f"{key}) {value}" for key, value in question.get("options", {}).items()
        )
        lines.append("")
        lines.append("Reply " + "/".join(question.get("options", {})))
        return "\n".join(lines)

    @staticmethod
    def format_scene(scene, question=None):
        if scene.get("reveal"):
            return scene["message"]
        if question is None:
            question_id = scene.get("question_id")
            if not question_id:
                raise KeyError(
                    f"Scene '{scene.get('scene_id')}' requires a selected question"
                )
            question = QuestionService().load_question(question_id)
        return f"{scene['message']}\n\n{SmsService.format_question(question)}"

    @staticmethod
    def format_scene_messages(scene, question=None):
        message = SmsService.format_scene(scene, question)
        marker = scene.get("sms_split_before")
        if marker is None:
            return [message]
        if not isinstance(marker, str) or not marker or message.count(marker) != 1:
            raise ValueError("Scene requires a unique SMS split marker")
        first, second = message.split(marker, 1)
        if not first.strip() or not (marker + second).strip():
            raise ValueError("Scene requires two non-empty SMS parts")
        parts = [f"Part 1/2\n\n{first}", f"Part 2/2\n\n{marker}{second}"]
        if any(len(part) > SmsService.MAX_SMS_CHARACTERS for part in parts):
            raise ValueError("Scene SMS parts must not exceed 1600 characters")
        return parts
