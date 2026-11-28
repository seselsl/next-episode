import logging

from flask import Flask

from config import Config


def create_app(config_object=None):
    app = Flask(__name__)
    app.config.from_object(config_object or Config)
    app.logger.setLevel(logging.INFO)

    from app.extensions import db
    db.init_app(app)

    from app.api.adventures import api_bp
    from app.webhooks.stripe import stripe_bp
    from app.webhooks.twilio import twilio_bp
    app.register_blueprint(api_bp)
    app.register_blueprint(twilio_bp)
    app.register_blueprint(stripe_bp)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    from app.admin import admin_bp
    app.register_blueprint(admin_bp)

    with app.app_context():
        db.create_all()
        from app.scheduler.jobs import start_scheduler
        start_scheduler(app)

    return app
