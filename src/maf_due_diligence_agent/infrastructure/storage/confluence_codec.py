"""Confluence storage XHTML with a safe rendering and a lossless Markdown source."""

from __future__ import annotations

import base64
import hashlib
import json
import xml.etree.ElementTree as ET
from html import escape
from typing import Any

from markdown_it import MarkdownIt

from ...domain.errors import StorageIntegrityError

_AC = "http://atlassian.com/content"
_NS = {"ac": _AC}
_METADATA_TITLE = "MAF metadata v1"
_SOURCE_TITLE = "MAF Markdown source v1"


def _code(title: str, text: str, language: str) -> str:
    cdata = text.replace("]]>", "]]]]><![CDATA[>")
    return (
        '<ac:structured-macro ac:name="code">'
        f'<ac:parameter ac:name="title">{escape(title)}</ac:parameter>'
        f'<ac:parameter ac:name="language">{language}</ac:parameter>'
        f"<ac:plain-text-body><![CDATA[{cdata}]]></ac:plain-text-body>"
        "</ac:structured-macro>"
    )


def _expand(title: str, body: str) -> str:
    return (
        '<ac:structured-macro ac:name="expand">'
        f'<ac:parameter ac:name="title">{escape(title)}</ac:parameter>'
        f"<ac:rich-text-body>{body}</ac:rich-text-body></ac:structured-macro>"
    )


def encode_page(metadata: dict[str, Any], markdown: str | None = None) -> str:
    data = {**metadata, "format": "maf-report-store-v1"}
    rendered = ""
    source = ""
    if markdown is not None:
        raw = markdown.encode("utf-8")
        data.update(
            source_base64=base64.b64encode(raw).decode("ascii"),
            byte_size=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
        )
        renderer = MarkdownIt("commonmark", {"html": False, "xhtmlOut": True}).enable("table")
        # Do not embed remotely loaded images in confidential report pages.
        renderer.add_render_rule(
            "image", lambda self, tokens, index, options, env: escape(tokens[index].content)
        )
        rendered = renderer.render(markdown)
        source = _expand("Markdown source", _code(_SOURCE_TITLE, markdown, "none"))
    else:
        rendered = f"<h1>{escape(str(data.get('label', '')))}</h1><p>Draft assessment dossier.</p>"
    management = _expand(
        "Agent-managed metadata — do not edit",
        _code(_METADATA_TITLE, json.dumps(data, ensure_ascii=True), "json"),
    )
    return rendered + source + management


def decode_page(storage: str) -> tuple[dict[str, Any], str | None]:
    if (
        not isinstance(storage, str)
        or "<!DOCTYPE" in storage.upper()
        or "<!ENTITY" in storage.upper()
    ):
        raise StorageIntegrityError("Invalid managed page storage.")
    try:
        data = _peek_metadata(storage)
        markdown = None
        if data.get("kind") == "report":
            raw = base64.b64decode(data["source_base64"], validate=True)
            markdown = raw.decode("utf-8")
            if (
                type(data["byte_size"]) is not int
                or len(raw) != data["byte_size"]
                or hashlib.sha256(raw).hexdigest() != data["sha256"]
                or _source_body(storage) != markdown.replace("\r\n", "\n").replace("\r", "\n")
            ):
                raise ValueError
        return data, markdown
    except (ET.ParseError, ValueError, TypeError, KeyError, UnicodeError) as exc:
        raise StorageIntegrityError("Managed page metadata or Markdown source is invalid.") from exc


def peek_metadata(storage: str) -> dict[str, Any] | None:
    """Best-effort metadata extraction, without validating report content integrity.

    Used only to classify a managed page as foreign (not ours / not even a
    recognisable MAF page) before deciding whether a stricter integrity
    failure should be surfaced instead of silently skipped. A ``None``
    result means the page cannot even be parsed as a MAF-managed page.
    """
    if (
        not isinstance(storage, str)
        or "<!DOCTYPE" in storage.upper()
        or "<!ENTITY" in storage.upper()
    ):
        return None
    try:
        return _peek_metadata(storage)
    except (ET.ParseError, ValueError, TypeError, KeyError, UnicodeError):
        return None


def _bodies(storage: str, *, metadata_only: bool = False) -> dict[str, str]:
    root = ET.fromstring(
        f'<root xmlns:ac="{_AC}" xmlns:ri="http://atlassian.com/resource/identifier">'
        + storage
        + "</root>"
    )
    bodies: dict[str, str] = {}
    for macro in root.findall(".//ac:structured-macro", _NS):
        if macro.get(f"{{{_AC}}}name") != "code":
            continue
        title = next(
            (
                p.text
                for p in macro.findall("ac:parameter", _NS)
                if p.get(f"{{{_AC}}}name") == "title"
            ),
            None,
        )
        if title not in ({_METADATA_TITLE} if metadata_only else {_METADATA_TITLE, _SOURCE_TITLE}):
            continue
        body = macro.find("ac:plain-text-body", _NS)
        if title in bodies or body is None:
            raise ValueError
        bodies[title] = body.text or ""
    return bodies


def _source_body(storage: str) -> str:
    return _bodies(storage)[_SOURCE_TITLE]


def _peek_metadata(storage: str) -> dict[str, Any]:
    bodies = _bodies(storage, metadata_only=True)
    data = json.loads(bodies[_METADATA_TITLE])
    if not isinstance(data, dict) or data.get("format") != "maf-report-store-v1":
        raise ValueError
    return data
