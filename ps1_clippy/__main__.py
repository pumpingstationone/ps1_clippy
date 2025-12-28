"""Entry point for PS1 Clippy bot."""

import logging
import sys

from ps1_clippy.config import Config
from ps1_clippy.bot.client import ClippyBot


def main() -> None:
    """Run the bot."""
    # Configure logging
    logging.basicConfig(
        level=getattr(logging, Config.LOG_LEVEL),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    logger = logging.getLogger(__name__)

    # Validate configuration
    errors = Config.validate()
    if errors:
        for error in errors:
            logger.error(error)
        sys.exit(1)

    # Run the bot
    logger.info("Starting PS1 Clippy...")
    bot = ClippyBot()
    bot.run(Config.BOT_TOKEN)


if __name__ == "__main__":
    main()
