"""Request schemas and rules for the admin API."""

from datetime import datetime, timezone
import re
from typing import Optional

from pydantic import (
    BaseModel,
    ConfigDict,
    StrictBool,
    StrictInt,
    StrictStr,
    field_validator,
)

from app.models.adventure import AdventureStatus

ALLOWED_STATUS_VALUES = {
    AdventureStatus.ACTIVE,
    AdventureStatus.PAYWALL,
    AdventureStatus.WAITING_EPISODE,
    AdventureStatus.RELEASING_EPISODE,
    AdventureStatus.COMPLETED,
    AdventureStatus.OPTED_OUT,
}
# RELEASING is a transient lock owned by the delivery code, and an opt-out is
# only reversed by the player's own START message.
SETTABLE_STATUSES = ALLOWED_STATUS_VALUES - {AdventureStatus.RELEASING_EPISODE}
ALLOWED_TRANSITIONS = {
    AdventureStatus.ACTIVE: {
        AdventureStatus.PAYWALL,
        AdventureStatus.WAITING_EPISODE,
        AdventureStatus.COMPLETED,
        AdventureStatus.OPTED_OUT,
    },
    AdventureStatus.PAYWALL: {
        AdventureStatus.ACTIVE,
        AdventureStatus.WAITING_EPISODE,
        AdventureStatus.COMPLETED,
        AdventureStatus.OPTED_OUT,
    },
    AdventureStatus.WAITING_EPISODE: {
        AdventureStatus.ACTIVE,
        AdventureStatus.PAYWALL,
        AdventureStatus.COMPLETED,
        AdventureStatus.OPTED_OUT,
    },
    AdventureStatus.COMPLETED: {
        AdventureStatus.ACTIVE,
        AdventureStatus.PAYWALL,
        AdventureStatus.WAITING_EPISODE,
        AdventureStatus.OPTED_OUT,
    },
    AdventureStatus.OPTED_OUT: set(),
    AdventureStatus.RELEASING_EPISODE: set(),
}
EPISODE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_]{1,64}$")
IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def validate_status_transition(current, new):
    if new == current:
        return None
    if new not in ALLOWED_TRANSITIONS.get(current, set()):
        return f"status cannot change from {current} to {new}"
    return None


def to_naive_utc(value):
    """The database stores naive UTC; convert aware values and assume UTC otherwise."""
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


class AdventureRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    phone_number: Optional[StrictStr] = None
    player_name: Optional[StrictStr] = None
    delivery_target: Optional[StrictStr] = None
    delivery_time: Optional[StrictStr] = None
    delivery_timezone: Optional[StrictStr] = None
    sms_consent: Optional[StrictBool] = None
    episode_id: Optional[StrictStr] = None
    episode_number: Optional[StrictInt] = None
    current_scene_id: Optional[StrictStr] = None
    status: Optional[StrictStr] = None
    mistakes: Optional[StrictInt] = None
    question_attempts: Optional[StrictInt] = None
    hints_used: Optional[StrictInt] = None
    questions_answered: Optional[StrictInt] = None
    current_question_id: Optional[StrictStr] = None
    purchased: Optional[StrictBool] = None
    next_available_at: Optional[datetime] = None
    next_episode_available_at: Optional[datetime] = None
    episode_available_at: Optional[datetime] = None
    last_episode_sent_at: Optional[datetime] = None
    consented_at: Optional[datetime] = None
    opted_out_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    @field_validator(
        "episode_number", "mistakes", "question_attempts", "hints_used",
        "questions_answered",
    )
    @classmethod
    def non_negative(cls, value):
        if value is not None and value < 0:
            raise ValueError("must be a non-negative integer")
        return value

    @field_validator("status")
    @classmethod
    def known_status(cls, value):
        if value is not None and value not in SETTABLE_STATUSES:
            raise ValueError(f"must be one of {sorted(SETTABLE_STATUSES)}")
        return value

    @field_validator("delivery_target")
    @classmethod
    def known_target(cls, value):
        if value is not None and value not in {"parent", "child"}:
            raise ValueError("must be 'parent' or 'child'")
        return value

    @field_validator("delivery_time")
    @classmethod
    def valid_time(cls, value):
        if value is not None and not TIME_PATTERN.match(value):
            raise ValueError("must use HH:MM (24-hour)")
        return value

    @field_validator("delivery_timezone")
    @classmethod
    def valid_timezone(cls, value):
        if value is not None:
            from zoneinfo import ZoneInfo

            try:
                ZoneInfo(value)
            except Exception as exc:
                raise ValueError("must be an IANA timezone name") from exc
        return value

    @field_validator("episode_id")
    @classmethod
    def valid_episode_id_format(cls, value):
        if value is not None and not EPISODE_ID_PATTERN.match(value):
            raise ValueError("must contain only letters, digits and underscores")
        return value

    @field_validator("current_scene_id", "current_question_id")
    @classmethod
    def valid_identifier(cls, value):
        if value is not None and not IDENTIFIER_PATTERN.match(value):
            raise ValueError("contains invalid characters")
        return value

    @field_validator("player_name")
    @classmethod
    def valid_player_name(cls, value):
        if value is not None and len(value) > 80:
            raise ValueError("must be 80 characters or fewer")
        return value

    @field_validator(
        "next_available_at", "next_episode_available_at", "episode_available_at",
        "last_episode_sent_at", "consented_at", "opted_out_at", "completed_at",
    )
    @classmethod
    def naive_utc(cls, value):
        return None if value is None else to_naive_utc(value)


class StoryMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    phone_number: StrictStr
    episode_id: StrictStr
    scene_id: StrictStr
    player_name: Optional[StrictStr] = None
    question_id: Optional[StrictStr] = None

    @field_validator("player_name")
    @classmethod
    def valid_player_name(cls, value):
        if value and len(value) > 80:
            raise ValueError("must be 80 characters or fewer")
        return value


class ParentLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parent_phone_number: StrictStr
    parent_consent: StrictBool


class UnlockEpisodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    episode_id: StrictStr

    @field_validator("episode_id")
    @classmethod
    def valid_episode_id_format(cls, value):
        if not EPISODE_ID_PATTERN.match(value):
            raise ValueError("must contain only letters, digits and underscores")
        return value


class RepairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fixes: list[StrictStr]


def format_validation_error(error):
    first = error.errors()[0]
    field = ".".join(str(part) for part in first["loc"]) or "body"
    if first["type"] == "extra_forbidden":
        return f"Unknown fields: {field}"
    message = first["msg"].removeprefix("Value error, ")
    if first["type"] in {"missing", "string_type", "bool_type", "int_type"}:
        message = {
            "missing": "is required",
            "string_type": "must be a string",
            "bool_type": "must be a boolean",
            "int_type": "must be a non-negative integer",
        }[first["type"]]
    return f"{field} {message}"
