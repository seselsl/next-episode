import logging
import os

from flask import Flask
from sqlalchemy import inspect, text

from config import Config, normalize_database_url


def _is_production(app):
    environment = (
        os.getenv("APP_ENV")
        or os.getenv("FLASK_ENV")
        or os.getenv("ENVIRONMENT")
        or os.getenv("ENV")
        or app.config.get("ENVIRONMENT")
        or app.config.get("APP_ENV")
        or app.config.get("FLASK_ENV")
        or "development"
    )
    return str(environment).lower() in {"production", "prod"} or os.getenv(
        "RENDER", ""
    ).lower() in {"1", "true", "yes"}


def create_app(config_object=None):
    app = Flask(__name__)
    app.config.from_object(config_object or Config)
    if not app.config.get("SESSION_COOKIE_SAMESITE"):
        app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    if _is_production(app):
        app.config["SESSION_COOKIE_SECURE"] = True
    app.logger.setLevel(logging.INFO)
    app.config["SQLALCHEMY_DATABASE_URI"] = normalize_database_url(
        app.config["SQLALCHEMY_DATABASE_URI"]
    )
    if (
        _is_production(app)
        and app.config["SQLALCHEMY_DATABASE_URI"].lower().startswith("sqlite:")
    ):
        raise RuntimeError(
            "Production requires a PostgreSQL DATABASE_URL; SQLite is not allowed."
        )

    from app.extensions import db, limiter, migrate
    if _is_production(app):
        from werkzeug.middleware.proxy_fix import ProxyFix

        # Render terminates TLS at one proxy; without this every client shares its IP.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.config.setdefault("RATELIMIT_STORAGE_URI", "memory://")
    db.init_app(app)
    migrate.init_app(app, db)
    limiter.init_app(app)

    from app.api.adventures import (
        api_bp,
        get_episode,
        get_episode_scene,
        list_episodes,
    )
    from app.webhooks.stripe import stripe_bp
    from app.webhooks.twilio import twilio_bp
    app.register_blueprint(api_bp)
    app.add_url_rule("/episodes", "list_episodes_page", list_episodes)
    app.add_url_rule("/episodes/<episode_id>", "get_episode_page", get_episode)
    app.add_url_rule(
        "/episodes/<episode_id>/scenes/<scene_id>",
        "get_episode_scene_page",
        get_episode_scene,
    )
    app.register_blueprint(twilio_bp)
    app.register_blueprint(stripe_bp)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    from app.admin import admin_bp
    app.register_blueprint(admin_bp)
    from app.admin_ops import admin_ops_bp
    app.register_blueprint(admin_ops_bp)
    from app.public import public_bp
    app.register_blueprint(public_bp)
    from app.parent import parent_bp
    app.register_blueprint(parent_bp)

    with app.app_context():
        if db.engine.dialect.name == "sqlite":
            db.create_all()
            columns = {column["name"] for column in inspect(db.engine).get_columns("adventures")}
            additions = {
                "question_attempts": "INTEGER NOT NULL DEFAULT 0",
                "hints_used": "INTEGER NOT NULL DEFAULT 0",
                "questions_answered": "INTEGER NOT NULL DEFAULT 0",
                "current_question_id": "VARCHAR(64)",
                "purchased": "BOOLEAN NOT NULL DEFAULT 0",
                "player_name": "VARCHAR(80)",
                "delivery_target": "VARCHAR(16) NOT NULL DEFAULT 'parent'",
                "delivery_time": "VARCHAR(5) NOT NULL DEFAULT '19:13'",
                "delivery_timezone": (
                    "VARCHAR(64) NOT NULL DEFAULT 'Europe/London'"
                ),
                "parent_phone_number": "VARCHAR(32)",
                "dashboard_token_hash": "VARCHAR(64)",
                "is_paused": "BOOLEAN NOT NULL DEFAULT 0",
                "episode_number": "INTEGER NOT NULL DEFAULT 1",
                "next_episode_available_at": "DATETIME",
                "episode_available_at": "DATETIME",
                "last_episode_sent_at": "DATETIME",
                "checkout_package": "VARCHAR(16)",
                "checkout_session_id": "VARCHAR(128)",
                "checkout_url": "TEXT",
                "checkout_started_at": "DATETIME",
                "sms_consent": "BOOLEAN NOT NULL DEFAULT 0",
                "consented_at": "DATETIME",
                "opted_out_at": "DATETIME",
            }
            for name, definition in additions.items():
                if name not in columns:
                    db.session.execute(
                        text(f"ALTER TABLE adventures ADD COLUMN {name} {definition}")
                    )
            db.session.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_adventures_dashboard_token_hash "
                "ON adventures (dashboard_token_hash)"
            ))
            purchase_columns = {
                column["name"]
                for column in inspect(db.engine).get_columns("season_purchases")
            }
            purchase_additions = {
                "package": "VARCHAR(16) NOT NULL DEFAULT 'standard'",
                "amount_pence": "INTEGER NOT NULL DEFAULT 299",
                "currency": "VARCHAR(3) NOT NULL DEFAULT 'gbp'",
                "stripe_payment_id": "VARCHAR(128)",
                "paid_at": "DATETIME",
            }
            for name, definition in purchase_additions.items():
                if name not in purchase_columns:
                    db.session.execute(
                        text(f"ALTER TABLE season_purchases ADD COLUMN {name} {definition}")
                    )
            db.session.execute(
                text("UPDATE adventures SET status = 'ACTIVE' WHERE status = 'PENALTY'")
            )
            db.session.commit()
        from app.scheduler.jobs import start_scheduler
        start_scheduler(app)

    return app
