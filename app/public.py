import re

from flask import Blueprint, flash, redirect, render_template, request, url_for
from twilio.base.exceptions import TwilioRestException

from app.services.adventure_service import AdventureService
from app.services.sms_service import SmsConfigurationError

public_bp = Blueprint("public", __name__)


def normalize_phone_number(value):
    phone_number = re.sub(r"[\s()-]", "", str(value or "").strip())
    if not re.fullmatch(r"\+[1-9]\d{7,14}", phone_number):
        return None
    return phone_number


@public_bp.get("/")
def home():
    return render_template("public/home.html")


@public_bp.get("/terms")
def terms():
    return render_template("public/terms.html")


@public_bp.get("/privacy")
def privacy():
    return render_template("public/privacy.html")


@public_bp.post("/start")
def quick_start():
    name = str(request.form.get("name", "")).strip()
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
            player_name=name,
            sms_consent=True,
        )
    except FileNotFoundError:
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
        return redirect(url_for("public.home", adventure=adventure.id))
    flash(
        f"Adventure started for {name}. "
        "Twilio accepted the Platform 13 opening message. It should arrive shortly.",
        "success",
    )
    return redirect(url_for("public.home", adventure=adventure.id))
