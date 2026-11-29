from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Set
from urllib.parse import urlparse


def load_dotenv(env_path: str | Path = ".env") -> dict[str, str]:
    """Load simple KEY=VALUE lines from .env without external dependencies."""
    loaded: dict[str, str] = {}
    path = Path(env_path)
    if not path.is_file():
        return loaded
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
            loaded[key] = value
    return loaded


def _extract_host(url: str) -> str:
    parsed = urlparse(url.strip())
    return (parsed.hostname or "").lower()


@dataclass
class AgentConfig:
    sandbox_mode: str = "mock"  # "mock" | "http"
    sandbox_base_url: str = "https://hackathon.girisimciler.co/api/v1"
    sandbox_api_key: str = ""
    sandbox_email: str = ""
    sandbox_password: str = ""
    sandbox_auth_header: str = "Authorization"
    sandbox_auth_prefix: str = "Bearer"

    llm_provider: str = "offline"  # "offline" | "openai"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"

    db_path: str = "runs/latest/agent.db"
    runs_dir: str = "runs"
    kill_switch: bool = False
    kill_switch_file: str = ".kill_switch"

    max_follow_ups: int = 3
    http_timeout_seconds: float = 20.0
    max_retries: int = 4
    retry_base_delay: float = 0.5
    ab_experiment_name: str = "opening_and_team_probe"

    extra_allowed_hosts: Set[str] = field(default_factory=set)

    @classmethod
    def from_env(cls, env_path: str | Path = ".env") -> "AgentConfig":
        load_dotenv(env_path)
        return cls(
            sandbox_mode=os.getenv("SANDBOX_MODE", "mock").lower(),
            sandbox_base_url=os.getenv(
                "SANDBOX_BASE_URL", "https://hackathon.girisimciler.co/api/v1"
            ),
            sandbox_api_key=os.getenv("SANDBOX_API_KEY", ""),
            sandbox_email=os.getenv("SANDBOX_EMAIL", ""),
            sandbox_password=os.getenv("SANDBOX_PASSWORD", ""),
            sandbox_auth_header=os.getenv("SANDBOX_AUTH_HEADER", "Authorization"),
            sandbox_auth_prefix=os.getenv("SANDBOX_AUTH_PREFIX", "Bearer"),
            llm_provider=os.getenv("LLM_PROVIDER", "offline").lower(),
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            db_path=os.getenv("DB_PATH", "runs/latest/agent.db"),
            runs_dir=os.getenv("RUNS_DIR", "runs"),
            kill_switch=os.getenv("KILL_SWITCH", "false").lower() in ("1", "true", "yes"),
            max_follow_ups=int(os.getenv("MAX_FOLLOW_UPS", "3")),
            ab_experiment_name=os.getenv(
                "AB_EXPERIMENT_NAME", "opening_and_team_probe"
            ),
        )

    @property
    def allowed_hosts(self) -> Set[str]:
        hosts: Set[str] = set(h.lower() for h in self.extra_allowed_hosts if h)
        for url in (self.sandbox_base_url, self.openai_base_url):
            host = _extract_host(url)
            if host:
                hosts.add(host)
        return hosts

    def is_kill_switch_active(self) -> bool:
        if self.kill_switch:
            return True
        return Path(self.kill_switch_file).exists()

    def is_url_allowed(self, url: str) -> bool:
        """Hard network allowlist — prevents reaching any real external person or service."""
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        host = (parsed.hostname or "").lower()
        return bool(host) and host in self.allowed_hosts
