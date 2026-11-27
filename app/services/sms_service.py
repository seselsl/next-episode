from flask import current_app


class SmsService:
    def send_sms(self, to_number, body):
        account_sid = current_app.config.get("TWILIO_ACCOUNT_SID")
        auth_token = current_app.config.get("TWILIO_AUTH_TOKEN")
        from_number = current_app.config.get("TWILIO_FROM_NUMBER")
        if not all((account_sid, auth_token, from_number)):
            current_app.logger.info("SMS (Twilio not configured) to %s: %s", to_number, body)
            return None

        from twilio.rest import Client
        client = Client(account_sid, auth_token)
        return client.messages.create(body=body, from_=from_number, to=to_number)

    def send_scene(self, phone_number, scene):
        options = scene["question"].get("options", {})
        option_text = "\n".join(f"{key}: {value}" for key, value in options.items())
        message = scene["message"]
        if scene["question"].get("prompt"):
            message += "\n\n" + scene["question"]["prompt"]
        elif option_text:
            message += "\n\n" + option_text
        if scene.get("question"):
            message += "\n\nReply " + "/".join(options.keys()) if options else message
        return self.send_sms(phone_number, message)

    def send_success(self, phone_number, message):
        return self.send_sms(phone_number, f"Correct!\n\n{message}")

    def send_failure(self, phone_number):
        return self.send_sms(
            phone_number,
            "❌ Not quite.\nThe train is not ready for you.\nThe next clue arrives in 10 minutes.",
        )
