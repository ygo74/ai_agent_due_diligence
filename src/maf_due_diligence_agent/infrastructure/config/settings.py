from functools import cached_property
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "MAF Due Diligence Agent"
    app_version: str = "0.1.0"
    environment: Literal["development", "staging", "production"] = "development"
    debug: bool = False
    responses_progress_enabled: bool = True
    host: str = "0.0.0.0"
    port: int = 8000
    public_base_url: str = "http://localhost:8000"

    foundry_openai_endpoint: str = ""
    foundry_api_key: str = Field(default="", repr=False)
    foundry_model: str = ""

    agents_file: Path = Path("AGENTS.md")
    workflow_file: Path = Path("WORKFLOW.md")

    skills_enabled: bool = True
    skills_path: Path = Path("skills")
    enabled_skills: str = "bank-diligence,architecture-auditor,bank-diligence-orchestrator"
    report_store: Literal["local", "confluence"] = "local"
    confluence_mcp_url: str = ""
    confluence_mcp_token: str = Field(default="", repr=False)
    confluence_base_url: str = ""
    confluence_space_key: str = ""
    confluence_parent_page_id: str = ""
    confluence_mcp_timeout_seconds: int = Field(default=30, ge=1, le=300)
    confluence_mcp_max_result_bytes: int = Field(default=10_000_000, gt=0)
    reports_root: Path = Path("data/reports")
    max_report_bytes: int = Field(default=1_000_000, gt=0)
    max_dossier_bytes: int = Field(default=10_000_000, gt=0)
    research_mcp_url: str = ""
    research_mcp_token: str = Field(default="", repr=False)
    research_search_tool: str = "search"
    research_fetch_tool: str = "fetch"
    research_query_argument: str = "query"
    research_url_argument: str = "url"
    research_timeout_seconds: int = Field(default=30, ge=1, le=300)
    research_max_result_chars: int = Field(default=100_000, gt=0)

    @model_validator(mode="after")
    def validate_report_store(self) -> "Settings":
        if self.max_report_bytes > self.max_dossier_bytes:
            raise ValueError("MAX_REPORT_BYTES must not exceed MAX_DOSSIER_BYTES.")
        if self.report_store == "confluence":
            url = urlsplit(self.confluence_mcp_url)
            local = url.hostname in {"localhost", "127.0.0.1", "::1"}
            if (
                not url.hostname
                or url.username is not None
                or url.password is not None
                or "#" in self.confluence_mcp_url
                or url.scheme not in {"http", "https"}
                or (url.scheme == "http" and not (local and self.environment == "development"))
            ):
                raise ValueError("Confluence MCP requires HTTPS, or local HTTP in development.")
            _ = url.port
            if (
                not self.confluence_space_key.strip()
                or not self.confluence_parent_page_id.isascii()
                or not self.confluence_parent_page_id.isdigit()
            ):
                raise ValueError("Configure CONFLUENCE_SPACE_KEY and CONFLUENCE_PARENT_PAGE_ID.")
        return self

    @property
    def skill_names(self) -> tuple[str, ...]:
        return tuple(_csv(self.enabled_skills))

    auth_enabled: bool = True
    oauth_issuer: str = ""
    oauth_jwks_url: str = ""
    oauth_audience: str = ""
    oauth_algorithms: str = "RS256"
    oauth_required_scopes: str = "agent.invoke"
    oauth_required_roles: str = ""
    oauth_roles_claim: str = ""
    oauth_leeway_seconds: int = 30

    @cached_property
    def required_scopes(self) -> frozenset[str]:
        return frozenset(_csv(self.oauth_required_scopes))

    @cached_property
    def required_roles(self) -> frozenset[str]:
        return frozenset(_csv(self.oauth_required_roles))

    @cached_property
    def algorithms(self) -> tuple[str, ...]:
        algorithms = tuple(_csv(self.oauth_algorithms))
        return algorithms or ("RS256",)

    @property
    def model_configured(self) -> bool:
        return bool(self.foundry_openai_endpoint and self.foundry_api_key and self.foundry_model)

    def openai_base_url(self) -> str:
        endpoint = self.foundry_openai_endpoint.rstrip("/")
        if not endpoint:
            return "http://127.0.0.1:1/openai/v1/"
        if endpoint.endswith("/openai/v1"):
            return f"{endpoint}/"
        return f"{endpoint}/openai/v1/"


def _csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]
