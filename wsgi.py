"""WSGI entry point. Use with a production WSGI server, not Flask's dev server."""
from app import app

__all__ = ["app"]
