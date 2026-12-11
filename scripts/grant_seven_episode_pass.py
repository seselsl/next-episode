"""Grant a complimentary seven-episode pass to an adventure. python -m scripts.grant_seven_episode_pass --adventure-id 1 --grant-id gift-20261204"""

import argparse

from flask import Flask

from config import Config
from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus, EpisodePass
from app.services.adventure_service import AdventureService
from app.services.episode_pass_service import PASS_7_EPISODES, create_pass


def grant_pass(adventure_id, grant_id):
    session_id = f"manual_7_episode:{adventure_id}:{grant_id}"
    if not grant_id.strip() or len(session_id) > 128:
        raise ValueError("Grant ID must be nonempty and fit in the grant reference")

    adventure = (
        Adventure.query.filter_by(id=adventure_id).with_for_update().first()
    )
    if adventure is None:
        raise ValueError("Adventure not found")

    service = AdventureService()
    episode = service.story_service.load_episode(adventure.episode_id)
    world = episode["world"]
    existing = EpisodePass.query.filter_by(stripe_session_id=session_id).first()
    if existing is not None:
        if (
            existing.phone_number != adventure.phone_number
            or existing.world != world
            or existing.product != PASS_7_EPISODES
            or existing.amount_pence != 0
        ):
            raise ValueError("Grant ID conflicts with an existing grant")
        return existing, False

    if adventure.status in {AdventureStatus.OPTED_OUT, AdventureStatus.RELEASING_EPISODE}:
        raise ValueError("Adventure is opted out or currently releasing an episode")
    if not adventure.sms_consent:
        raise ValueError("Adventure requires active SMS consent")
    next_episode = service.story_service.get_next_episode(adventure.episode_id)
    if next_episode is None or next_episode["world"] != world:
        raise ValueError("No next episode is available in this world")

    current = (
        EpisodePass.query.filter_by(
            phone_number=adventure.phone_number, world=world, replaced_at=None
        )
        .with_for_update()
        .first()
    )
    if current is not None and (current.remaining is None or current.remaining > 0):
        raise ValueError("Adventure already has a usable pass; no changes made")

    episode_pass = create_pass(
        adventure.phone_number, world, episode["season"], PASS_7_EPISODES, session_id
    )
    episode_pass.amount_pence = 0
    adventure.purchased = True
    if adventure.status in {AdventureStatus.PAYWALL, AdventureStatus.COMPLETED}:
        adventure.status = AdventureStatus.WAITING_EPISODE
        adventure.next_episode_available_at = service.next_scheduled_release(adventure)
    db.session.commit()
    return episode_pass, True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adventure-id", type=int, required=True)
    parser.add_argument(
        "--grant-id",
        required=True,
        help="Unique reference for this grant; reuse it when retrying",
    )
    args = parser.parse_args()

    app = Flask(__name__)
    app.config.from_object(Config)
    db.init_app(app)
    with app.app_context():
        try:
            episode_pass, created = grant_pass(args.adventure_id, args.grant_id)
        except ValueError as exc:
            db.session.rollback()
            parser.exit(1, f"Grant failed: {exc}\n")
        print(
            f"{'Granted' if created else 'Already granted'}: "
            f"pass {episode_pass.id}, {episode_pass.remaining} episodes remaining. "
            "No SMS sent."
        )


if __name__ == "__main__":
    main()
