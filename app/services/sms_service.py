from flask import current_app
from twilio.rest import Client

from app.services.question_service import QuestionService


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
    def send_sms(self, to_number, body):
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
        if not any((api_key, api_secret, auth_token)):
            missing.append("Twilio API credentials")
        if not from_number and not messaging_service_sid:
            missing.append("TWILIO_FROM_NUMBER or TWILIO_MESSAGING_SERVICE_SID")
        if missing:
            current_app.logger.warning(
                "Twilio SMS skipped: missing configuration (%s)", ", ".join(missing)
            )
            return None

        destination_hint = (
            f"ending in {to_number[-4:]}" if len(to_number) >= 4 else "unknown"
        )
        sender_type = "Messaging Service" if messaging_service_sid else "From number"
        current_app.logger.debug(
            "Sending Twilio SMS to destination %s via %s",
            destination_hint,
            sender_type,
        )
        client = twilio_client()
        message_args = {"body": body, "to": to_number}
        if messaging_service_sid:
            message_args["messaging_service_sid"] = messaging_service_sid
        else:
            message_args["from_"] = from_number
        try:
            message = client.messages.create(**message_args)
        except Exception:
            current_app.logger.exception("Twilio SMS request failed")
            raise
        current_app.logger.info(
            "Twilio accepted SMS (sid=%s, status=%s)",
            message.sid,
            message.status,
        )
        return message

    def send_scene(self, phone_number, scene, question=None):
        return self.send_sms(phone_number, self.format_scene(scene, question))

    def send_transition(self, phone_number, on_success, next_scene, question=None):
        message = f"{on_success}\n\n{self.format_scene(next_scene, question)}"
        return self.send_sms(phone_number, message)

    def send_hint_retry(self, phone_number, question, hint, story_message=None):
        prefix = f"{story_message}\n\n" if story_message else ""
        message = f"{prefix}Hint: {hint}\n\n{self.format_question(question)}"
        return self.send_sms(phone_number, message)

    def send_question_only(self, phone_number, question):
        return self.send_sms(phone_number, self.format_question(question))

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
