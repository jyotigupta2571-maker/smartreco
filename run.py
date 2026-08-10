"""
SmartReco — Flask development entry point.
Usage:
    python run.py
Or with gunicorn for production:
    gunicorn "app:create_app()" --bind 0.0.0.0:5000 --workers 2
"""
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
