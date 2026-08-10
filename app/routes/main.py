"""Main user-facing routes."""
from flask import Blueprint, render_template, request, redirect, url_for
from flask_login import login_required, current_user
from app.models import db, Product, Event
from app.agent.recommendation_service import get_latest_recommendation

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    categories = db.session.query(Product.category).filter_by(is_active=True).distinct().all()
    categories = [c[0] for c in categories]
    featured = Product.query.filter_by(is_active=True).order_by(Product.created_at.desc()).limit(6).all()
    return render_template("user/index.html", categories=categories, featured=featured)


@main_bp.route("/courses")
def courses():
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "")
    level = request.args.get("level", "")

    query = Product.query.filter_by(is_active=True)
    if q:
        query = query.filter(
            db.or_(
                Product.title.ilike(f"%{q}%"),
                Product.description.ilike(f"%{q}%"),
                Product.tags.ilike(f"%{q}%"),
            )
        )
    if category:
        query = query.filter(Product.category == category)
    if level:
        query = query.filter(Product.level == level)

    products = query.order_by(Product.created_at.desc()).all()
    categories = db.session.query(Product.category).filter_by(is_active=True).distinct().all()
    categories = [c[0] for c in categories]

    return render_template(
        "user/courses.html",
        products=products,
        categories=categories,
        q=q,
        selected_category=category,
        selected_level=level,
    )


@main_bp.route("/course/<int:product_id>")
def course_detail(product_id):
    product = Product.query.get_or_404(product_id)
    related = (
        Product.query
        .filter(Product.category == product.category, Product.id != product_id, Product.is_active == True)
        .limit(4)
        .all()
    )
    return render_template("user/course_detail.html", product=product, related=related)


@main_bp.route("/recommendations")
@login_required
def recommendations():
    rec = get_latest_recommendation(current_user.id)
    from app.models import Event
    event_count = Event.query.filter_by(user_id=current_user.id).count()
    return render_template("user/recommendations.html", rec=rec, event_count=event_count)


@main_bp.route("/dashboard")
@login_required
def dashboard():
    rec = get_latest_recommendation(current_user.id)
    recent_events = (
        Event.query
        .filter_by(user_id=current_user.id)
        .order_by(Event.created_at.desc())
        .limit(10)
        .all()
    )
    event_count = Event.query.filter_by(user_id=current_user.id).count()
    return render_template(
        "user/dashboard.html",
        rec=rec,
        recent_events=recent_events,
        event_count=event_count,
    )
