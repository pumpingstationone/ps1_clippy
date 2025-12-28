"""Configuration management for PS1 Clippy."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


class Config:
    """Bot configuration loaded from environment variables."""

    # Discord
    BOT_TOKEN: str = os.getenv("DISCORD_BOT_TOKEN", "")
    GUILD_ID: int = int(os.getenv("DISCORD_GUILD_ID", "0"))
    HELP_CHANNEL_ID: int = int(os.getenv("DISCORD_HELP_CHANNEL_ID", "0"))
    HELPER_ROLE: str = os.getenv("DISCORD_HELPER_ROLE", "Helper")

    # Session
    SESSION_TIMEOUT_MINUTES: int = int(os.getenv("SESSION_TIMEOUT_MINUTES", "30"))

    # Paths
    BASE_DIR: Path = Path(__file__).parent.parent
    FLOWS_DIR: Path = BASE_DIR / "flows"
    FLOWS_CACHE_DIR: Path = BASE_DIR / ".flows_cache"

    # GitHub Flows Repository (optional)
    FLOWS_GITHUB_REPO: str = os.getenv("FLOWS_GITHUB_REPO", "")
    FLOWS_GITHUB_BRANCH: str = os.getenv("FLOWS_GITHUB_BRANCH", "main")
    FLOWS_GITHUB_PATH: str = os.getenv("FLOWS_GITHUB_PATH", "flows")
    GITHUB_TOKEN: str = os.getenv("GITHUB_TOKEN", "")

    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    @classmethod
    def validate(cls) -> list[str]:
        """Validate required configuration. Returns list of errors."""
        errors = []
        if not cls.BOT_TOKEN:
            errors.append("DISCORD_BOT_TOKEN is required")
        if not cls.GUILD_ID:
            errors.append("DISCORD_GUILD_ID is required")
        if not cls.FLOWS_DIR.exists():
            errors.append(f"Flows directory not found: {cls.FLOWS_DIR}")
        return errors
