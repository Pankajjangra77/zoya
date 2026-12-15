"""Typed settings loaded from the environment / .env (prefix ``SWIGGY_AGENT_``).

Secrets are ``SecretStr`` so they never show up in reprs or logs.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class SwiggyEnvironment(StrEnum):
    MOCK = "mock"  # our local mock server: synthetic data, fault injection, no account
    STAGING = "staging"  # seeded data, no real orders; needs redirect URI allowlisting
    PROD = "prod"  # YOUR REAL ACCOUNT; writes are blocked unless allow_prod_writes


_REMOTE_BASE_URLS = {
    SwiggyEnvironment.PROD: "https://mcp.swiggy.com",
    SwiggyEnvironment.STAGING: "https://mcp-staging.swiggy.com",  # [VERIFY] auth host on staging
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SWIGGY_AGENT_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Safest default: nothing touches Swiggy unless .env names an environment.
    swiggy_env: SwiggyEnvironment = SwiggyEnvironment.MOCK
    mock_base_url: str = "http://127.0.0.1:8787"
    # Real orders are possible only with this set, and only for the manual demo script.
    allow_prod_writes: bool = False
    redirect_uri: str = "http://localhost:8765/callback"
    oauth_scope: str = "mcp:tools"
    oauth_client_name: str = "swiggy-agent (dev)"
    oauth_token_encoding: Literal["json", "form"] = "json"  # noqa: S105 (not a secret)
    http_timeout_s: float = 30.0

    data_dir: Path = Path(".data")
    vault_master_keys: SecretStr = Field(
        default=SecretStr(""), description="Comma-separated Fernet keys, newest first"
    )
    user_hash_pepper: SecretStr = Field(default=SecretStr(""))

    @property
    def mcp_base_url(self) -> str:
        if self.swiggy_env is SwiggyEnvironment.MOCK:
            return self.mock_base_url
        return _REMOTE_BASE_URLS[self.swiggy_env]

    @property
    def writes_blocked(self) -> bool:
        return self.swiggy_env is SwiggyEnvironment.PROD and not self.allow_prod_writes

    @property
    def auth_base_url(self) -> str:
        return f"{self.mcp_base_url}/auth"

    @property
    def master_keys(self) -> list[str]:
        return [
            k.strip() for k in self.vault_master_keys.get_secret_value().split(",") if k.strip()
        ]

    @property
    def pepper(self) -> bytes:
        return self.user_hash_pepper.get_secret_value().encode("utf-8")
