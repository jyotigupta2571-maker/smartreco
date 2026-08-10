"""
Recommendation service — handles triggering logic, caching, and DB writes.
Ensures we don't call the LLM on every single user action.
"""
import json
import logging
from datetime import datetime, timedelta

from app.models import db, Event, Recommendation, Product, User
from app.agent.recommendation_agent import run_recommendation_agent

logger = logging.getLogger(__name__)

# Trigger thresholds
MIN_EVENTS_TO_TRIGGER = 5          # Need at least N events
MIN_EVENTS_SINCE_LAST_REC = 3      # Regenerate after N new events
MAX_RECO_AGE_HOURS = 6             # Regenerate if rec is older than N hours
RECENT_EVENTS_WINDOW_HOURS = 24    # Only consider last 24h of events


def should_regenerate(user_id: int, current_event_count: int) -> bool:
    """
    Decide whether to (re)generate recommendations.
    Rules:
    1. Not enough events yet → skip
    2. No existing recommendation → generate
    3. New events since last recommendation ≥ threshold → regenerate
    4. Existing recommendation too old → regenerate
    """
    if current_event_count < MIN_EVENTS_TO_TRIGGER:
        return False

    last_rec = (
        Recommendation.query
        .filter_by(user_id=user_id)
        .order_by(Recommendation.created_at.desc())
        .first()
    )

    if last_rec is None:
        return True

    # Check age
    age = datetime.utcnow() - last_rec.created_at
    if age > timedelta(hours=MAX_RECO_AGE_HOURS):
        return True

    # Check new events since last rec
    new_events = Event.query.filter(
        Event.user_id == user_id,
        Event.created_at > last_rec.created_at
    ).count()

    return new_events >= MIN_EVENTS_SINCE_LAST_REC


def get_recent_events_for_user(user_id: int) -> list:
    """Fetch recent events enriched with product info."""
    cutoff = datetime.utcnow() - timedelta(hours=RECENT_EVENTS_WINDOW_HOURS)
    events = (
        Event.query
        .filter(Event.user_id == user_id, Event.created_at >= cutoff)
        .order_by(Event.created_at.desc())
        .limit(50)
        .all()
    )

    result = []
    for e in events:
        meta = {}
        if e.meta:
            try:
                meta = json.loads(e.meta)
            except Exception:
                pass

        row = {
            "event_type": e.event_type,
            "product_id": e.product_id,
            "product_title": None,
            "category": None,
            "metadata": meta,
            "created_at": e.created_at.isoformat(),
        }
        if e.product:
            row["product_title"] = e.product.title
            row["category"] = e.product.category
        result.append(row)
    return result


def trigger_recommendation(user_id: int) -> bool:
    """
    Check if we should regenerate and do so if needed.
    Returns True if a new recommendation was created.
    """
    user = User.query.get(user_id)
    if not user:
        return False

    event_count = Event.query.filter_by(user_id=user_id).count()

    if not should_regenerate(user_id, event_count):
        return False

    events = get_recent_events_for_user(user_id)

    try:
        result = run_recommendation_agent(user, events)
    except Exception as e:
        logger.error(f"Agent failed for user {user_id}: {e}")
        return False

    rec = Recommendation(
        user_id=user_id,
        narrative=result["narrative"],
        product_ids=json.dumps(result["product_ids"]),
        trigger_event_count=event_count,
        model_used=result.get("model_used", ""),
    )
    db.session.add(rec)
    db.session.commit()
    logger.info(f"New recommendation created for user {user_id}")
    return True


def get_latest_recommendation(user_id: int) -> dict | None:
    """
    Get the latest recommendation for a user with full product details.
    Returns None if no recommendation exists.
    """
    rec = (
        Recommendation.query
        .filter_by(user_id=user_id)
        .order_by(Recommendation.created_at.desc())
        .first()
    )
    if not rec:
        return None

    try:
        product_ids = json.loads(rec.product_ids)
    except Exception:
        product_ids = []

    products = []
    if product_ids:
        products = Product.query.filter(
            Product.id.in_(product_ids),
            Product.is_active == True
        ).all()
        # Preserve recommendation order
        id_to_product = {p.id: p for p in products}
        products = [id_to_product[pid] for pid in product_ids if pid in id_to_product]

    return {
        "id": rec.id,
        "narrative": rec.narrative,
        "products": [p.to_dict() for p in products],
        "created_at": rec.created_at,
        "model_used": rec.model_used,
    }
