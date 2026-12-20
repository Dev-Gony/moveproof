"""WSGI entry point: gunicorn app:app  /  flask --app app run  /  python app.py"""
from moveproof.app import app, create_app  # noqa: F401

if __name__ == "__main__":
    import os

    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5057")), debug=False)
