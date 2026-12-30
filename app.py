"""Startdatei für `flask --app app`, gunicorn (`app:app`) und `python app.py`."""
import os

from flask_migrate import upgrade

from tennis import create_app
from tennis.extensions import db

app = create_app()

if __name__ == "__main__":
    with app.app_context():
        upgrade()

    app.run(
        debug=os.environ.get("FLASK_DEBUG", "true").lower() in ("1", "true", "yes"),
        host=os.environ.get("FLASK_HOST", "127.0.0.1"),
        port=int(os.environ.get("FLASK_PORT", 5000)),
    )
