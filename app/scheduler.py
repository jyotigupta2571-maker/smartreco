"""
APScheduler job: daily personalized recommendation email digest.
Runs at 17:00 UTC every day for users active in the last 24 hours.
"""
import json
import logging
import os
import smtplib
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)


def send_daily_digest(app):
    """
    For each user who has been active in the last 24 hours,
    ensure they have a fresh recommendation and email it to them.
    """
    with app.app_context():
        from app.models import db, User, Event, Recommendation, Product
        from app.agent.recommendation_service import (
            get_recent_events_for_user,
            get_latest_recommendation,
            trigger_recommendation,
        )

        cutoff = datetime.utcnow() - timedelta(hours=24)
        active_user_ids = (
            db.session.query(Event.user_id)
            .filter(Event.created_at >= cutoff)
            .distinct()
            .all()
        )
        active_user_ids = [r[0] for r in active_user_ids]

        if not active_user_ids:
            logger.info("Daily digest: no active users in last 24h")
            return

        logger.info(f"Daily digest: sending to {len(active_user_ids)} users")

        for user_id in active_user_ids:
            user = User.query.get(user_id)
            if not user or user.role == "admin":
                continue
            try:
                # Force regeneration for digest
                _force_regen_for_user(user)
                rec = get_latest_recommendation(user_id)
                if rec:
                    _send_email_digest(user, rec)
                    # Mark as emailed
                    reco = Recommendation.query.get(rec["id"])
                    if reco:
                        reco.is_emailed = True
                        db.session.commit()
            except Exception as e:
                logger.error(f"Digest error for user {user_id}: {e}")


def _force_regen_for_user(user):
    """Force a fresh recommendation ignoring normal thresholds."""
    from app.models import db, Event, Recommendation
    from app.agent.recommendation_service import get_recent_events_for_user
    from app.agent.recommendation_agent import run_recommendation_agent

    events = get_recent_events_for_user(user.id)
    if not events:
        return

    result = run_recommendation_agent(user, events)
    rec = Recommendation(
        user_id=user.id,
        narrative=result["narrative"],
        product_ids=json.dumps(result["product_ids"]),
        trigger_event_count=len(events),
        model_used=result.get("model_used", ""),
    )
    db.session.add(rec)
    db.session.commit()


def _send_email_digest(user, rec: dict):
    """Send a recommendation email digest to the user."""
    smtp_host = os.environ.get("SMTP_HOST", "")
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_user = os.environ.get("SMTP_USER", "")
    smtp_pass = os.environ.get("SMTP_PASS", "")
    from_email = os.environ.get("FROM_EMAIL", smtp_user)

    if not smtp_host or not smtp_user:
        logger.info(f"Email not configured — skipping digest for {user.email}")
        return

    products = rec.get("products", [])
    product_lines = "\n".join([
        f"  • {p['title']} ({p['category']}) — ${p['price']}"
        for p in products
    ])
    html_products = "".join([
        f"<li><strong>{p['title']}</strong> — {p['category']} — <em>${p['price']}</em></li>"
        for p in products
    ])

    text_body = f"""Hi {user.name},

Your personalized SmartReco recommendations for today:

{rec['narrative']}

Recommended for you:
{product_lines}

Discover more at SmartReco — https://smartreco.example.com

— The SmartReco Team
"""

    html_body = f"""<html><body style="font-family:sans-serif;max-width:600px;margin:auto">
<h2 style="color:#3b82d4">Your SmartReco Daily Digest 🎯</h2>
<p>Hi <strong>{user.name}</strong>,</p>
<p style="line-height:1.7">{rec['narrative']}</p>
<h3>Recommended for You</h3>
<ul style="line-height:2">{html_products}</ul>
<hr/>
<p style="color:#888;font-size:12px">Powered by SmartReco AI · Unsubscribe</p>
</body></html>"""

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Your personalized learning digest, {user.name} 🚀"
    msg["From"] = from_email
    msg["To"] = user.email
    msg.attach(MIMEText(text_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP(smtp_host, smtp_port) as server:
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.sendmail(from_email, [user.email], msg.as_string())

    logger.info(f"Digest email sent to {user.email}")
