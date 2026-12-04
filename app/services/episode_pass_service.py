"""Pass operations participate in the caller's database transaction."""

from datetime import datetime, timezone

from sqlalchemy import or_, update

from app.extensions import db
from app.models.adventure import EpisodePass, EpisodeUnlock


PASS_7_EPISODES = "PASS_7_EPISODES"
PASS_30_EPISODES = "PASS_30_EPISODES"
PASS_FULL_SEASON = "PASS_FULL_SEASON"
PRODUCTS = {
    PASS_7_EPISODES: (299, 7),
    PASS_30_EPISODES: (899, 30),
    PASS_FULL_SEASON: (2099, None),
}


def create_pass(phone_number, world, season, product, session_id, payment_id=None):
    if product not in PRODUCTS:
        raise ValueError("Unknown pass product")
    if not phone_number or not world or not session_id:
        raise ValueError("Phone number, world and checkout session are required")
    if product == PASS_FULL_SEASON and (not isinstance(season, int) or season < 1):
        raise ValueError("A valid season is required for a full season pass")
    existing = EpisodePass.query.filter_by(stripe_session_id=session_id).first()
    if existing is not None:
        if (
            existing.phone_number != phone_number
            or existing.world != world
            or existing.product != product
            or existing.season != (season if product == PASS_FULL_SEASON else None)
            or existing.stripe_payment_id != payment_id
        ):
            raise ValueError("Checkout session does not match the recorded purchase")
        return existing
    amount_pence, remaining = PRODUCTS[product]
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    previous_passes = (
        EpisodePass.query.filter(
            EpisodePass.phone_number == phone_number,
            EpisodePass.world == world,
            EpisodePass.replaced_at.is_(None),
        )
        .with_for_update()
        .all()
    )
    for previous_pass in previous_passes:
        previous_pass.replaced_at = now
    db.session.flush()
    purchase = EpisodePass(
        phone_number=phone_number,
        world=world,
        season=season if product == PASS_FULL_SEASON else None,
        product=product,
        remaining=remaining,
        amount_pence=amount_pence,
        stripe_session_id=session_id,
        stripe_payment_id=payment_id,
        paid_at=now,
    )
    db.session.add(purchase)
    db.session.flush()
    return purchase


def _available_pass(phone_number, episode):
    return (
        EpisodePass.query.filter(
            EpisodePass.phone_number == phone_number,
            EpisodePass.world == episode["world"],
            EpisodePass.replaced_at.is_(None),
            or_(
                EpisodePass.remaining > 0,
                (EpisodePass.product == PASS_FULL_SEASON)
                & (EpisodePass.season == episode["season"]),
            ),
        )
        .order_by(EpisodePass.id.desc())
        .with_for_update()
        .first()
    )


def available_pass(phone_number, episode):
    return _available_pass(phone_number, episode)


def _is_free_episode(episode):
    return episode["episode_id"].endswith("_ep1")


def can_unlock_episode(phone_number, episode):
    return _is_free_episode(episode) or EpisodeUnlock.query.filter_by(
        phone_number=phone_number, episode_id=episode["episode_id"]
    ).first() is not None or _available_pass(phone_number, episode) is not None


def unlock_episode(phone_number, episode):
    if _is_free_episode(episode):
        return True
    episode_id = episode["episode_id"]
    if EpisodeUnlock.query.filter_by(
        phone_number=phone_number, episode_id=episode_id
    ).first():
        return True
    purchase = _available_pass(phone_number, episode)
    if purchase is None:
        return False
    if purchase.remaining is not None:
        result = db.session.execute(
            update(EpisodePass)
            .where(
                EpisodePass.id == purchase.id,
                EpisodePass.replaced_at.is_(None),
                EpisodePass.remaining > 0,
            )
            .values(remaining=EpisodePass.remaining - 1)
        )
        if result.rowcount != 1:
            return False
    db.session.add(
        EpisodeUnlock(
            phone_number=phone_number,
            episode_id=episode_id,
            episode_pass_id=purchase.id,
        )
    )
    db.session.flush()
    return True
