from flask import Blueprint, render_template

from app.models.adventure import Adventure

admin_bp = Blueprint("admin", __name__)


@admin_bp.get("/admin/adventures")
def adventures():
    rows = Adventure.query.order_by(Adventure.started_at.desc()).all()
    return render_template("admin/adventures.html", adventures=rows)
