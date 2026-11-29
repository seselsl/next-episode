import logging

from flask import Flask
from sqlalchemy import inspect, text

from config import Config


def create_app(config_object=None):
    app = Flask(__name__)
    app.config.from_object(config_object or Config)
    app.logger.setLevel(logging.INFO)

    from app.extensions import db
    db.init_app(app)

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
    from app.public import public_bp
    app.register_blueprint(public_bp)

    with app.app_context():
        db.create_all()
        if db.engine.dialect.name == "sqlite":
            columns = {column["name"] for column in inspect(db.engine).get_columns("adventures")}
            additions = {
                "question_attempts": "INTEGER NOT NULL DEFAULT 0",
                "hints_used": "INTEGER NOT NULL DEFAULT 0",
                "questions_answered": "INTEGER NOT NULL DEFAULT 0",
                "current_question_id": "VARCHAR(64)",
                "purchased": "BOOLEAN NOT NULL DEFAULT 0",
                "player_name": "VARCHAR(80)",
                "sms_consent": "BOOLEAN NOT NULL DEFAULT 0",
                "consented_at": "DATETIME",
                "opted_out_at": "DATETIME",
            }
            for name, definition in additions.items():
                if name not in columns:
                    db.session.execute(
                        text(f"ALTER TABLE adventures ADD COLUMN {name} {definition}")
                    )
            db.session.execute(
                text("UPDATE adventures SET status = 'ACTIVE' WHERE status = 'PENALTY'")
            )
            db.session.commit()
        from app.scheduler.jobs import start_scheduler
        start_scheduler(app)

    return app
