from urllib.parse import parse_qsl, quote, urlsplit


def validate_report_base_url(value: str) -> str:
    if not value:
        return ""
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or any(char.isspace() or ord(char) < 32 or char in '<>"`\\\\' for char in value)
    ):
        raise ValueError(
            "Report base URL must be an HTTP(S) URL without credentials, query or fragment."
        )
    _ = parsed.port
    return value.rstrip("/")


def validate_page_url(value: str) -> str:
    """Validate a complete, safe HTTP(S) page URL.

    Unlike :func:`validate_report_base_url`, a query string is permitted
    (Confluence page links commonly carry one), but credentials and
    fragments are still rejected and the value is never rewritten (no
    trailing-slash stripping), since it already identifies an exact page.
    """
    if not value:
        return ""
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or any(
            any(
                secret in key.lower()
                for secret in (
                    "token",
                    "secret",
                    "password",
                    "credential",
                    "api_key",
                    "apikey",
                    "authorization",
                )
            )
            for key, _value in parse_qsl(parsed.query)
        )
        or any(char.isspace() or ord(char) < 32 or char in '<>"`\\\\' for char in value)
    ):
        raise ValueError("Report page URL must be an HTTP(S) URL without credentials or fragment.")
    _ = parsed.port
    return value


def local_report_url(base_url: str, dossier_id: str, relative_path: str) -> str:
    if not base_url:
        return ""
    return (
        f"{base_url}/v1/dossiers/{quote(dossier_id, safe='')}/reports/"
        f"{quote(relative_path, safe='/')}"
    )
