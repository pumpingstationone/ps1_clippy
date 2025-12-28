"""Discord UI views and components."""

import logging
from typing import Callable, Optional

import discord

from ps1_clippy.flow import ActionType, Button, ButtonStyle, Node

logger = logging.getLogger(__name__)


def style_to_discord(style: ButtonStyle) -> discord.ButtonStyle:
    """Convert flow ButtonStyle to Discord ButtonStyle."""
    mapping = {
        ButtonStyle.PRIMARY: discord.ButtonStyle.primary,
        ButtonStyle.SECONDARY: discord.ButtonStyle.secondary,
        ButtonStyle.SUCCESS: discord.ButtonStyle.success,
        ButtonStyle.DANGER: discord.ButtonStyle.danger,
    }
    return mapping.get(style, discord.ButtonStyle.primary)


class FlowButton(discord.ui.Button):
    """A button in the flow navigation."""

    def __init__(
        self,
        button: Button,
        callback_fn: Callable,
        row: int = 0,
    ):
        super().__init__(
            label=button.label,
            style=style_to_discord(button.style),
            row=row,
        )
        self.button_data = button
        self.callback_fn = callback_fn

    async def callback(self, interaction: discord.Interaction) -> None:
        """Handle button click."""
        await self.callback_fn(interaction, self.button_data)


class BackButton(discord.ui.Button):
    """Back navigation button."""

    def __init__(self, callback_fn: Callable, row: int = 4):
        super().__init__(
            label="← Back",
            style=discord.ButtonStyle.secondary,
            row=row,
        )
        self.callback_fn = callback_fn

    async def callback(self, interaction: discord.Interaction) -> None:
        """Handle back button click."""
        await self.callback_fn(interaction)


class RestartButton(discord.ui.Button):
    """Restart flow button."""

    def __init__(self, callback_fn: Callable, row: int = 4):
        super().__init__(
            label="🔄 Start Over",
            style=discord.ButtonStyle.secondary,
            row=row,
        )
        self.callback_fn = callback_fn

    async def callback(self, interaction: discord.Interaction) -> None:
        """Handle restart button click."""
        await self.callback_fn(interaction)


class FlowView(discord.ui.View):
    """View containing flow navigation buttons."""

    def __init__(
        self,
        node: Node,
        button_callback: Callable,
        back_callback: Optional[Callable] = None,
        restart_callback: Optional[Callable] = None,
        can_go_back: bool = False,
        timeout: float = 1800,  # 30 minutes
    ):
        super().__init__(timeout=timeout)

        # Add flow buttons (max 5 per row, max 4 rows for buttons)
        row = 0
        for i, button in enumerate(node.buttons):
            if i > 0 and i % 5 == 0:
                row += 1
            if row > 3:  # Reserve row 4 for nav buttons
                logger.warning(f"Too many buttons in node {node.id}, truncating")
                break
            self.add_item(FlowButton(button, button_callback, row=row))

        # Add navigation buttons on bottom row
        if can_go_back and back_callback:
            self.add_item(BackButton(back_callback))

        if restart_callback:
            self.add_item(RestartButton(restart_callback))


class RestartConfirmView(discord.ui.View):
    """Confirmation view for restarting an active session."""

    def __init__(self, restart_callback: Callable, continue_callback: Callable):
        super().__init__(timeout=60)
        self.restart_callback = restart_callback
        self.continue_callback = continue_callback

    @discord.ui.button(label="Restart", style=discord.ButtonStyle.danger)
    async def restart(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        """Restart the session."""
        await self.restart_callback(interaction)

    @discord.ui.button(label="Continue where I left off", style=discord.ButtonStyle.primary)
    async def continue_session(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        """Continue the existing session."""
        await self.continue_callback(interaction)


def create_embed(node: Node) -> Optional[discord.Embed]:
    """Create a Discord embed from a node's embed config."""
    if not node.embed:
        return None

    embed = discord.Embed(
        title=node.embed.title,
        description=node.embed.description,
        color=node.embed.color,
    )

    if node.embed.url:
        embed.url = node.embed.url

    return embed
