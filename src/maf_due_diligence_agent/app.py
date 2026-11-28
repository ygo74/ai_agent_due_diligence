"""Compatibility entry point for the application factory."""

from .bootstrap.application import create_app

__all__ = ["create_app"]
