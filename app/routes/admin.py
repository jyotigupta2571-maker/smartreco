"""Admin blueprint — product management with dual-write."""
from functools import wraps
from flask import Blueprint, render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user
from app.models import db, Product, User, Event, Recommendation
from app.vector_store import upsert_product, delete_product

admin_bp = Blueprint("admin", __name__)


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin():
            abort(403)
        return f(*args, **kwargs)
    return decorated


@admin_bp.route("/")
@login_required
@admin_required
def dashboard():
    product_count = Product.query.count()
    user_count = User.query.filter_by(role="user").count()
    event_count = Event.query.count()
    reco_count = Recommendation.query.count()
    recent_products = Product.query.order_by(Product.created_at.desc()).limit(5).all()
    return render_template(
        "admin/dashboard.html",
        product_count=product_count,
        user_count=user_count,
        event_count=event_count,
        reco_count=reco_count,
        recent_products=recent_products,
    )


@admin_bp.route("/products")
@login_required
@admin_required
def products():
    products = Product.query.order_by(Product.created_at.desc()).all()
    return render_template("admin/products.html", products=products)


@admin_bp.route("/products/new", methods=["GET", "POST"])
@login_required
@admin_required
def new_product():
    if request.method == "POST":
        product = Product(
            title=request.form["title"],
            description=request.form["description"],
            category=request.form["category"],
            price=float(request.form["price"]),
            level=request.form.get("level", "Beginner"),
            instructor=request.form.get("instructor", ""),
            image_url=request.form.get("image_url", ""),
            tags=request.form.get("tags", ""),
        )
        db.session.add(product)
        db.session.flush()  # get ID before commit

        # Dual-write: SQL first, then vector store
        upsert_product(product)
        db.session.commit()

        flash(f'Product "{product.title}" created and indexed.', "success")
        return redirect(url_for("admin.products"))

    return render_template("admin/product_form.html", product=None, action="Create")


@admin_bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def edit_product(product_id):
    product = Product.query.get_or_404(product_id)

    if request.method == "POST":
        product.title = request.form["title"]
        product.description = request.form["description"]
        product.category = request.form["category"]
        product.price = float(request.form["price"])
        product.level = request.form.get("level", "Beginner")
        product.instructor = request.form.get("instructor", "")
        product.image_url = request.form.get("image_url", "")
        product.tags = request.form.get("tags", "")
        product.is_active = "is_active" in request.form

        # Dual-write: update SQL and vector store
        upsert_product(product)
        db.session.commit()

        flash(f'Product "{product.title}" updated and re-indexed.', "success")
        return redirect(url_for("admin.products"))

    return render_template("admin/product_form.html", product=product, action="Edit")


@admin_bp.route("/products/<int:product_id>/delete", methods=["POST"])
@login_required
@admin_required
def delete_product_route(product_id):
    product = Product.query.get_or_404(product_id)
    title = product.title

    # Dual-delete: remove from vector store first, then SQL
    delete_product(product_id)
    db.session.delete(product)
    db.session.commit()

    flash(f'Product "{title}" deleted.', "success")
    return redirect(url_for("admin.products"))


@admin_bp.route("/users")
@login_required
@admin_required
def users():
    users = User.query.order_by(User.created_at.desc()).all()
    return render_template("admin/users.html", users=users)
