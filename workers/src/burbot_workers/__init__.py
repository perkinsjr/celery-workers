"""Celery worker entry points for Burbot."""

from .app import celery_app, create_celery_app

__all__ = ["celery_app", "create_celery_app"]
