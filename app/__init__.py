"""Raktárkezelő mini alkalmazás – Flask app factory."""
import os

from flask import Flask

from . import db
from .routes import bp

__version__ = "1.0.0"


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=os.environ.get("DATABASE_PATH", os.path.join(app.instance_path, "raktar.db")),
        APP_VERSION=os.environ.get("APP_VERSION", __version__),
        GIT_SHA=os.environ.get("GIT_SHA", "local"),
    )
    if test_config:
        app.config.update(test_config)

    os.makedirs(os.path.dirname(app.config["DATABASE"]) or ".", exist_ok=True)

    db.init_app(app)
    with app.app_context():
        db.init_db()

    app.register_blueprint(bp)
    return app
