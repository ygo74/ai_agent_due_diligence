"""Microsoft Agent Framework application package."""


def create_app(*args, **kwargs):
    from .bootstrap.application import create_app as factory

    return factory(*args, **kwargs)


__all__ = ["create_app"]
