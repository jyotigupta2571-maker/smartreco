"""
API blueprint — handles behavioral event tracking and on-demand recommendation refresh.
All endpoints are JSON-only and require authentication.
"""
import json
import threading
import logging
from datetime import datetime

from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user

from app.models import db, Event, Product
from app.agent.recommendation_service import trigger_recommendation, get_latest_recommendation

api_bp = Blueprint("api", __name__)
logger = logging.getLogger(__name__)


# ─── Event Tracking ──────────────────────────────────────────────────────────

VALID_EVENT_TYPES = {
    "product_view", "search", "category_click",
    "page_view", "time_spent", "course_click", "add_to_cart",
}


@api_bp.route("/events", methods=["POST"])
@login_required
def track_events():
    """
    Accept a batch of behavioral events from the frontend.
    Non-blocking: events are stored synchronously (fast DB insert),
    and recommendation trigger runs in a background thread.
    """
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "No JSON body"}), 400

    events_data = data if isinstance(data, list) else [data]
    if len(events_data) > 50:
        events_data = events_data[:50]  # Hard cap

    inserted = 0
    for item in events_data:
        event_type = item.get("event_type", "")
        if event_type not in VALID_EVENT_TYPES:
            continue

        product_id = item.get("product_id")
        # Validate product_id if provided
        if product_id:
            product_id = int(product_id)
            if not Product.query.get(product_id):
                product_id = None

        metadata = item.get("metadata", {})
        event = Event(
            user_id=current_user.id,
            event_type=event_type,
            product_id=product_id,
            meta=json.dumps(metadata) if metadata else None,
            session_id=item.get("session_id", ""),
        )
        db.session.add(event)
        inserted += 1

    if inserted > 0:
        db.session.commit()
        # Trigger recommendation check in background — non-blocking
        user_id = current_user.id
        thread = threading.Thread(
            target=_maybe_trigger_recommendation,
            args=(user_id,),
            daemon=True,
        )
        thread.start()

    return jsonify({"status": "ok", "inserted": inserted})


def _maybe_trigger_recommendation(user_id: int):
    """Background thread: check and regenerate recommendations if needed."""
    from app import create_app
    try:
        trigger_recommendation(user_id)
    except Exception as e:
        logger.error(f"Background reco trigger failed for user {user_id}: {e}")


# ─── Recommendation Fetch ─────────────────────────────────────────────────────

@api_bp.route("/recommendations/latest")
@login_required
def latest_recommendation():
    rec = get_latest_recommendation(current_user.id)
    if not rec:
        return jsonify({"recommendation": None})
    # Serialize dates
    result = {
        "id": rec["id"],
        "narrative": rec["narrative"],
        "products": rec["products"],
        "created_at": rec["created_at"].isoformat(),
        "model_used": rec["model_used"],
    }
    return jsonify({"recommendation": result})


@api_bp.route("/recommendations/refresh", methods=["POST"])
@login_required
def refresh_recommendation():
    """Force-trigger a new recommendation for the current user."""
    from app.models import Event
    event_count = Event.query.filter_by(user_id=current_user.id).count()
    if event_count < 3:
        return jsonify({"status": "not_enough_activity", "message": "Browse more courses to get personalized recommendations."})

    try:
        created = trigger_recommendation(current_user.id)
        rec = get_latest_recommendation(current_user.id)
        return jsonify({"status": "ok", "created": created, "recommendation": {
            "narrative": rec["narrative"] if rec else "",
            "products": rec["products"] if rec else [],
        }})
    except Exception as e:
        logger.error(f"Manual reco refresh failed: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500
