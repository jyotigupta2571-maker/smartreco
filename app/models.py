from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(20), default="user")  # "user" or "admin"
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    events = db.relationship("Event", backref="user", lazy="dynamic")
    recommendations = db.relationship("Recommendation", backref="user", lazy="dynamic")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def is_admin(self):
        return self.role == "admin"

    def __repr__(self):
        return f"<User {self.email}>"


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(100), nullable=False)
    price = db.Column(db.Float, nullable=False)
    level = db.Column(db.String(50), default="Beginner")  # Beginner, Intermediate, Advanced
    instructor = db.Column(db.String(100))
    image_url = db.Column(db.String(300))
    tags = db.Column(db.String(300))  # comma-separated
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "price": self.price,
            "level": self.level,
            "instructor": self.instructor,
            "image_url": self.image_url,
            "tags": self.tags or "",
        }

    def chroma_text(self):
        """Combined text for vector embedding."""
        return (
            f"Title: {self.title}\n"
            f"Category: {self.category}\n"
            f"Level: {self.level}\n"
            f"Tags: {self.tags or ''}\n"
            f"Description: {self.description}"
        )

    def __repr__(self):
        return f"<Product {self.title}>"


class Event(db.Model):
    """Tracks all user behavioral signals."""
    __tablename__ = "events"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    event_type = db.Column(db.String(50), nullable=False)
    # e.g. "product_view", "search", "category_click", "page_view", "time_spent"
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=True)
    meta = db.Column(db.Text)  # JSON string: search query, category, duration, etc.
    session_id = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    product = db.relationship("Product", foreign_keys=[product_id])

    def __repr__(self):
        return f"<Event {self.event_type} user={self.user_id}>"


class Recommendation(db.Model):
    """Stores generated recommendations for a user."""
    __tablename__ = "recommendations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    narrative = db.Column(db.Text, nullable=False)  # Persuasive AI-generated copy
    product_ids = db.Column(db.Text, nullable=False)  # JSON list of product IDs
    trigger_event_count = db.Column(db.Integer, default=0)
    model_used = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_emailed = db.Column(db.Boolean, default=False)

    def __repr__(self):
        return f"<Recommendation user={self.user_id} at={self.created_at}>"
