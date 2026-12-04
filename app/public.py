import re

from flask import Blueprint, flash, redirect, render_template, request, url_for
from twilio.base.exceptions import TwilioRestException

from app.services.adventure_service import AdventureService
from app.services.payment_service import (
    PaymentService,
    PASS_NAMES,
)
from app.services.phone_service import normalize_phone_number
from app.services.sms_service import SmsConfigurationError

public_bp = Blueprint("public", __name__)


@public_bp.get("/")
def home():
    return render_template("public/home.html")


@public_bp.get("/terms")
def terms():
    return render_template("public/terms.html")


@public_bp.get("/privacy")
def privacy():
    return render_template("public/privacy.html")


def _render_checkout(adventure, token):
    from app.models.adventure import EpisodePass

    episode = AdventureService().purchase_episode(adventure)
    active_pass = EpisodePass.query.filter_by(
        phone_number=adventure.phone_number,
        world=episode.get("world"),
        replaced_at=None,
    ).order_by(EpisodePass.id.desc()).first()
    has_access = bool(
        active_pass
        and (
            active_pass.remaining is not None
            and active_pass.remaining > 0
            or active_pass.product == "PASS_FULL_SEASON"
            and active_pass.season == int(episode.get("season", 1))
        )
    )
    return render_template(
        "public/purchase.html",
        adventure=adventure,
        token=token,
        season=episode.get("season", 1),
        story_title=episode.get("story_title", "Platform 13"),
        active_pass=active_pass if has_access else None,
        pass_name=PASS_NAMES.get(active_pass.product) if has_access else None,
    )


@public_bp.route("/checkout", methods=["GET", "POST"])
def checkout():
    from app.extensions import db
    from app.models.adventure import Adventure, AdventureStatus

    if request.method == "GET":
        return render_template("public/checkout.html")
    phone_number = normalize_phone_number(request.form.get("phone_number"))
    if phone_number is None:
        flash(
            "Enter a valid mobile number with its country code, for example "
            "+447700900123.",
            "danger",
        )
        return redirect(url_for("public.checkout"))
    adventures = (
        db.session.query(Adventure)
        .filter(Adventure.status != AdventureStatus.OPTED_OUT)
        .order_by(Adventure.started_at.desc())
        .all()
    )
    adventure = next(
        (
            candidate
            for candidate in adventures
            if normalize_phone_number(candidate.phone_number) == phone_number
        ),
        None,
    )
    if adventure is None:
        flash(
            "We could not find an adventure for that number. Start a free "
            "episode first.",
            "danger",
        )
        return redirect(url_for("public.checkout"))
    return redirect(
        url_for(
            "public.adventure_centre",
            adventure_id=adventure.id,
            token=PaymentService.create_purchase_token(adventure),
        )
    )


@public_bp.get("/adventure-centre/<int:adventure_id>/<token>")
def adventure_centre(adventure_id, token):
    from app.extensions import db
    from app.models.adventure import Adventure

    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        flash("That adventure could not be found.", "danger")
        return redirect(url_for("public.checkout"))
    if not PaymentService.validate_purchase_token(adventure_id, token):
        flash("This Adventure Centre link is invalid or has expired.", "danger")
        return redirect(url_for("public.checkout"))
    return _render_checkout(adventure, token)


@public_bp.get("/purchase/<int:adventure_id>/<token>")
def purchase(adventure_id, token):
    from app.extensions import db
    from app.models.adventure import Adventure

    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        flash("That adventure could not be found.", "danger")
        return redirect(url_for("public.home"))
    if not PaymentService.validate_purchase_token(adventure_id, token):
        flash("This package link is invalid or has expired.", "danger")
        return redirect(url_for("public.home"))
    return _render_checkout(adventure, token)


@public_bp.post("/purchase/<int:adventure_id>/<token>/<package>")
def purchase_package(adventure_id, token, package):
    from app.extensions import db
    from app.models.adventure import Adventure

    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        flash("That adventure could not be found.", "danger")
        return redirect(url_for("public.home"))
    if not PaymentService.validate_purchase_token(adventure_id, token):
        flash("This package link is invalid or has expired.", "danger")
        return redirect(url_for("public.home"))
    try:
        session = PaymentService().create_checkout_session(adventure, package)
    except (RuntimeError, ValueError) as exc:
        flash(str(exc), "danger")
        return redirect(
            url_for(
                "public.purchase",
                adventure_id=adventure_id,
                token=token,
            )
        )
    return redirect(session.url)


@public_bp.post("/purchase/<int:adventure_id>/<token>/collection/<world>")
def purchase_collection(adventure_id, token, world):
    from app.extensions import db
    from app.models.adventure import Adventure

    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        flash("That adventure could not be found.", "danger")
        return redirect(url_for("public.home"))
    if not PaymentService.validate_purchase_token(adventure_id, token):
        flash("This Adventure Centre link is invalid or has expired.", "danger")
        return redirect(url_for("public.checkout"))
    try:
        session = PaymentService().create_collection_checkout_session(
            adventure, world
        )
    except (RuntimeError, ValueError) as exc:
        flash(str(exc), "danger")
        return redirect(
            url_for(
                "public.adventure_centre",
                adventure_id=adventure_id,
                token=token,
            )
        )
    return redirect(session.url)


@public_bp.post(
    "/purchase/<int:adventure_id>/<token>/season/<world>/<int:season>"
)
def purchase_catalog_season(adventure_id, token, world, season):
    from app.extensions import db
    from app.models.adventure import Adventure

    adventure = db.session.get(Adventure, adventure_id)
    if adventure is None:
        flash("That adventure could not be found.", "danger")
        return redirect(url_for("public.home"))
    if not PaymentService.validate_purchase_token(adventure_id, token):
        flash("This Adventure Centre link is invalid or has expired.", "danger")
        return redirect(url_for("public.checkout"))
    try:
        checkout = PaymentService().create_checkout_session(
            adventure,
            "PASS_FULL_SEASON",
            world=world,
            season=season,
        )
    except (RuntimeError, ValueError) as exc:
        flash(str(exc), "danger")
        return redirect(
            url_for(
                "public.adventure_centre",
                adventure_id=adventure_id,
                token=token,
            )
        )
    return redirect(checkout.url)


@public_bp.post("/start")
def quick_start():
    name = str(request.form.get("name", "")).strip()
    episode_id = request.form.get("episode_id", "platform13_split_ep1")
    delivery_target = request.form.get("delivery_target", "parent")
    parent_phone_number = request.form.get("parent_phone_number") or None
    delivery_time = request.form.get("delivery_time", "19:13")
    delivery_timezone = request.form.get(
        "delivery_timezone", "Europe/London"
    )
    phone_number = normalize_phone_number(request.form.get("phone_number"))
    sms_consent = request.form.get("sms_consent") == "yes"
    if (
        not name
        or len(name) > 80
        or not re.fullmatch(r"[A-Za-z0-9 .'-]+", name)
    ):
        flash(
            "Please enter your name using basic letters, numbers, spaces or punctuation.",
            "danger",
        )
        return redirect(url_for("public.home"))
    if phone_number is None:
        flash(
            "Enter a valid mobile number with its country code, for example +447700900123.",
            "danger",
        )
        return redirect(url_for("public.home"))
    if not sms_consent:
        flash(
            "You must confirm SMS consent before starting the adventure.",
            "danger",
        )
        return redirect(url_for("public.home"))
    try:
        adventure = AdventureService().create_adventure(
            phone_number,
            episode_id=episode_id,
            player_name=name,
            sms_consent=True,
            delivery_target=delivery_target,
            delivery_time=delivery_time,
            delivery_timezone=delivery_timezone,
            parent_phone_number=parent_phone_number,
        )
    except (FileNotFoundError, ValueError) as exc:
        if isinstance(exc, ValueError):
            flash(str(exc), "danger")
            return redirect(url_for("public.home"))
        flash("The opening episode is temporarily unavailable.", "danger")
        return redirect(url_for("public.home"))
    except TwilioRestException as exc:
        flash(
            f"Twilio could not send the opening message (code {exc.code}). "
            "Please review the server logs and Twilio messaging settings.",
            "danger",
        )
        return redirect(url_for("public.home"))
    except SmsConfigurationError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("public.home"))
    delivery_status = getattr(adventure, "opening_message_status", "unknown")
    if delivery_status == "reused":
        flash(
            "You already have an active adventure for this phone number, "
            "so the opening message was not resent. Reply to your latest message "
            "or ask an administrator to reset the adventure.",
            "warning",
        )
        return redirect(
            url_for(
                "public.adventure_centre",
                adventure_id=adventure.id,
                token=PaymentService.create_purchase_token(adventure),
            )
        )
    from app.parent import try_send_dashboard_link

    dashboard_status = try_send_dashboard_link(adventure)
    if dashboard_status == "failed":
        flash(
            "Your adventure started, but the parent dashboard link could not be sent. "
            "Please contact support@mockmate.org.uk.",
            "warning",
        )
    elif dashboard_status == "simulated":
        flash("The parent dashboard link was simulated, not sent.", "warning")
    else:
        flash("The parent dashboard link was accepted for delivery by SMS.", "success")
    flash(
        f"Adventure started for {name}. "
        "Twilio accepted the Platform 13 opening message. It should arrive shortly.",
        "success",
    )
    return redirect(
        url_for(
            "public.adventure_centre",
            adventure_id=adventure.id,
            token=PaymentService.create_purchase_token(adventure),
        )
    )
