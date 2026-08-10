"""
Flask application factory.
"""
import os
import logging
from flask import Flask
from flask_login import LoginManager
from dotenv import load_dotenv

load_dotenv()

login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message_category = "info"


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-in-production")
    app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///smartreco.db")
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    # Logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    from app.models import db, User
    db.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    # Register blueprints
    from app.routes.auth import auth_bp
    from app.routes.main import main_bp
    from app.routes.admin import admin_bp
    from app.routes.api import api_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(api_bp, url_prefix="/api")

    with app.app_context():
        db.create_all()
        _seed_data(db)
        _init_vector_store()
        _start_scheduler(app)

    return app


def _seed_data(db):
    """Seed sample products and admin user on first run."""
    from app.models import User, Product
    from app.vector_store import rebuild_from_products

    # Create admin user
    if not User.query.filter_by(email="admin@smartreco.com").first():
        admin = User(name="Admin", email="admin@smartreco.com", role="admin")
        admin.set_password("admin123")
        db.session.add(admin)
        db.session.commit()

    # Seed products if empty
    if Product.query.count() == 0:
        products = [
            Product(title="Agentic AI & LangGraph Mastery",
                    description="Build autonomous AI agents using LangGraph, tool-calling, and multi-agent orchestration. Learn to design state machines, conditional edges, and production-ready agentic pipelines.",
                    category="Artificial Intelligence", price=89.99, level="Advanced",
                    instructor="Dr. Sarah Chen", tags="AI,agents,LangGraph,LLM,Python"),
            Product(title="RAG & Vector Databases in Production",
                    description="Master Retrieval-Augmented Generation from scratch. Implement semantic search with ChromaDB, Pinecone, and FAISS. Learn chunking, embedding strategies, and reranking.",
                    category="Artificial Intelligence", price=79.99, level="Intermediate",
                    instructor="James Hartwell", tags="RAG,vector,embeddings,ChromaDB,search"),
            Product(title="Large Language Models: Fine-Tuning & Deployment",
                    description="Go beyond prompting — fine-tune GPT-4, Claude, and open-source models. Deploy scalable LLM APIs with FastAPI. Covers LoRA, PEFT, and quantization.",
                    category="Artificial Intelligence", price=99.99, level="Advanced",
                    instructor="Dr. Priya Nair", tags="LLM,fine-tuning,GPT,deployment,Python"),
            Product(title="FastAPI for AI Engineers",
                    description="Build production-grade REST APIs optimized for AI workloads. Async endpoints, background tasks, dependency injection, and deployment on AWS/GCP.",
                    category="Backend Development", price=59.99, level="Intermediate",
                    instructor="Carlos Rivera", tags="FastAPI,Python,API,async,deployment"),
            Product(title="Machine Learning Fundamentals",
                    description="Complete ML foundations — supervised, unsupervised, and reinforcement learning. Scikit-learn, feature engineering, model evaluation, and real-world projects.",
                    category="Machine Learning", price=49.99, level="Beginner",
                    instructor="Prof. Amanda Black", tags="ML,sklearn,Python,statistics,data"),
            Product(title="Deep Learning with PyTorch",
                    description="From tensors to transformers. Build CNNs, RNNs, and attention-based architectures. Train on GPUs, optimize, and deploy production models.",
                    category="Deep Learning", price=89.99, level="Intermediate",
                    instructor="Dr. Michael Torres", tags="PyTorch,deep learning,neural networks,GPU"),
            Product(title="Natural Language Processing with Transformers",
                    description="Master modern NLP — BERT, GPT, T5, and beyond. Text classification, NER, summarization, translation, and building custom transformer pipelines.",
                    category="Natural Language Processing", price=74.99, level="Intermediate",
                    instructor="Dr. Yuki Tanaka", tags="NLP,transformers,BERT,text,classification"),
            Product(title="Python for Data Science",
                    description="Learn Python from scratch with a data science focus. Pandas, NumPy, Matplotlib, Seaborn, and Jupyter. Complete projects with real datasets.",
                    category="Data Science", price=39.99, level="Beginner",
                    instructor="Lisa Park", tags="Python,pandas,numpy,data,analysis"),
            Product(title="MLOps & Model Deployment",
                    description="Take models to production. CI/CD for ML, Docker, Kubernetes, MLflow, model monitoring, A/B testing, and managing ML infrastructure at scale.",
                    category="Machine Learning", price=84.99, level="Advanced",
                    instructor="Robert Kim", tags="MLOps,Docker,deployment,monitoring,production"),
            Product(title="Prompt Engineering & AI Product Design",
                    description="Master prompt engineering for GPT-4, Claude, and Gemini. Chain-of-thought, few-shot, and system prompts. Build AI-powered products from idea to launch.",
                    category="Artificial Intelligence", price=54.99, level="Beginner",
                    instructor="Emma Wilson", tags="prompting,GPT,product,AI,design"),
            Product(title="Computer Vision with OpenCV & YOLO",
                    description="Object detection, image classification, segmentation, and real-time video processing. Deploy CV models for production use cases.",
                    category="Deep Learning", price=79.99, level="Intermediate",
                    instructor="Dr. Alan Foster", tags="computer vision,OpenCV,YOLO,detection,image"),
            Product(title="Data Engineering with Apache Spark",
                    description="Build scalable data pipelines with Spark, Kafka, Airflow, and Databricks. Process terabytes of data efficiently in cloud environments.",
                    category="Data Engineering", price=89.99, level="Intermediate",
                    instructor="Sophia Martinez", tags="Spark,Kafka,pipeline,data,Airflow"),
        ]
        db.session.add_all(products)
        db.session.commit()
        rebuild_from_products(products)


def _init_vector_store():
    """Ensure vector store is in sync with DB on startup."""
    from app.models import Product
    from app.vector_store import rebuild_from_products, _get_collection
    try:
        col = _get_collection()
        count = col.count()
        if count == 0:
            active_products = Product.query.filter_by(is_active=True).all()
            if active_products:
                rebuild_from_products(active_products)
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"Vector store init error: {e}")


def _start_scheduler(app):
    """Start APScheduler for daily recommendation email digests."""
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
    from app.scheduler import send_daily_digest

    scheduler = BackgroundScheduler(daemon=True)
    # Run daily digest at 17:00 UTC
    scheduler.add_job(
        func=lambda: send_daily_digest(app),
        trigger=CronTrigger(hour=17, minute=0),
        id="daily_digest",
        replace_existing=True,
    )
    scheduler.start()
