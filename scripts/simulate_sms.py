"""Interactively simulate an adventure without sending SMS or using real data."""

import hashlib
import hmac
import json
import logging
import os
import time
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from xml.etree import ElementTree

from app import create_app
from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus
from app.services.adventure_service import AdventureService
from app.services.episode_pass_service import PASS_7_EPISODES, PRODUCTS
from app.services.phone_service import normalize_phone_number
from app.services.sms_service import SmsService
from app.services.story_service import StoryService


class SimulatorConfig:
    TESTING = True
    SECRET_KEY = "local-simulator-only"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    TWILIO_SMS_TEST_MODE = True
    REMINDERS_ENABLED = False
    PUBLIC_BASE_URL = "https://example.test"
    STRIPE_WEBHOOK_SECRET = "simulator-webhook-secret"


def main():
    environment = {
        "APP_ENV": "development",
        "FLASK_ENV": "development",
        "ENVIRONMENT": "development",
        "ENV": "development",
        "RENDER": "false",
    }
    with patch.dict(os.environ, environment), patch(
        "app.scheduler.jobs.start_scheduler"
    ):
        app = create_app(SimulatorConfig)
    app.logger.setLevel(logging.WARNING)

    story = StoryService()
    episodes = story.list_episodes()
    print("SMS simulator: no real SMS, payments, or database changes.")
    print("Available episodes:")
    for episode in episodes:
        print(f"  {episode['episode_id']} - {episode['title']}")

    phone = normalize_phone_number(input("\nPhone number (with country code): "))
    if phone is None:
        print("Invalid phone number.")
        return 1
    name = input("Player name: ").strip()
    if not name:
        print("Player name is required.")
        return 1
    selection = input("Episode ID or exact title: ").strip().casefold()
    matches = [
        episode for episode in episodes
        if selection in {episode["episode_id"].casefold(), episode["title"].casefold()}
    ]
    if len(matches) != 1:
        print("Episode not found or title is ambiguous; use an episode ID from the list.")
        return 1
    episode = matches[0]
    outgoing = []

    def capture_sms(service, destination, body):
        outgoing.append(body)
        return SimpleNamespace(sid="SIMULATED", status="queued")

    def show_messages():
        if not outgoing:
            print("\n[No outgoing SMS]")
        for body in outgoing:
            print(f"\n[Outgoing SMS]\n{body}")
        outgoing.clear()

    with patch.object(SmsService, "send_sms", capture_sms), app.app_context():
        service = AdventureService()
        scene = episode["scenes"][0]
        now = service._utc_now()
        adventure = Adventure(
            phone_number=phone,
            player_name=name,
            sms_consent=True,
            consented_at=now,
            episode_id=episode["episode_id"],
            episode_number=story.get_episode_number(episode["episode_id"]),
            current_scene_id=scene["scene_id"],
            status=AdventureStatus.ACTIVE,
            episode_available_at=now,
            last_episode_sent_at=now,
        )
        db.session.add(adventure)
        db.session.flush()
        question = service.select_scene_question(adventure, scene)
        service.sms_service.send_scene(
            phone, service.personalize_scene(scene, name), question
        )
        if scene.get("reveal"):
            service.complete_adventure(adventure, None)
        else:
            db.session.commit()
        adventure_id = adventure.id
        show_messages()
        print("\n[Simulation starts at the selected episode; purchase rules still apply to NEXT.]")
        print("[Type a reply, BUY, NEXT, HELP or STOP; type /quit to exit.]")
        print("[At the paywall, type PAID or /pay to simulate a 7 Episode Pass.]")

        client = app.test_client()
        while True:
            try:
                body = input("\nYour SMS: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nSimulation ended.")
                break
            if body.lower() == "/quit":
                print("Simulation ended.")
                break
            if body.lower() in {"paid", "/pay"}:
                db.session.expire_all()
                current = db.session.get(Adventure, adventure_id)
                if current.status != AdventureStatus.PAYWALL:
                    print("[Simulated payment is available only at the paywall.]")
                    continue
                current_episode = story.load_episode(current.episode_id)
                event = {
                    "type": "checkout.session.completed",
                    "data": {
                        "object": {
                            "id": f"cs_simulated_{uuid4().hex}",
                            "payment_status": "paid",
                            "metadata": {
                                "adventure_id": str(adventure_id),
                                "phone_number": phone,
                                "world": current_episode["world"],
                                "season": str(current_episode["season"]),
                                "product": PASS_7_EPISODES,
                                "amount_pence": str(PRODUCTS[PASS_7_EPISODES][0]),
                                "currency": "gbp",
                            },
                        },
                    },
                }
                payload = json.dumps(event).encode("utf-8")
                timestamp = int(time.time())
                signature = hmac.new(
                    app.config["STRIPE_WEBHOOK_SECRET"].encode("utf-8"),
                    str(timestamp).encode("ascii") + b"." + payload,
                    hashlib.sha256,
                ).hexdigest()
                response = client.post(
                    "/stripe/webhook",
                    data=payload,
                    headers={"Stripe-Signature": f"t={timestamp},v1={signature}"},
                    content_type="application/json",
                )
                result = response.get_json(silent=True)
                if response.status_code != 200 or not result or result.get("status") != "unlocked":
                    raise RuntimeError(
                        f"Simulated payment failed (HTTP {response.status_code}): "
                        f"{response.get_data(as_text=True)}"
                    )
                print("[Simulated 7 Episode Pass payment; no real charge.]")
                show_messages()
                db.session.expire_all()
                current = db.session.get(Adventure, adventure_id)
                print(f"[Adventure: {current.episode_id}, status: {current.status}]")
                continue
            response = client.post(
                "/twilio/reply",
                data={"From": phone, "Body": body, "MessageSid": "SIMULATED_INBOUND"},
            )
            if response.status_code != 200:
                raise RuntimeError(f"Webhook failed with HTTP {response.status_code}")
            if response.mimetype != "text/xml":
                raise RuntimeError("Webhook returned an unexpected response format")
            for message in ElementTree.fromstring(response.data).findall("Message"):
                outgoing.append("".join(message.itertext()))
            show_messages()
            db.session.expire_all()
            current = db.session.get(Adventure, adventure_id)
            print(f"[Adventure: {current.episode_id}, status: {current.status}]")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
