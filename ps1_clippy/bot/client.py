"""Discord bot client for PS1 Clippy."""

import logging
from typing import Optional

import discord
from discord import app_commands

from ps1_clippy.config import Config
from ps1_clippy.flow import ActionType, Button, FlowEngine

from .session import SessionManager, UserSession
from .views import FlowView, RestartConfirmView, create_embed

logger = logging.getLogger(__name__)


class ClippyBot(discord.Client):
    """PS1 Clippy Discord bot."""

    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.dm_messages = True
        super().__init__(intents=intents)

        self.tree = app_commands.CommandTree(self)
        self.flow_engine = FlowEngine(
            flows_dir=Config.FLOWS_DIR,
            cache_dir=Config.FLOWS_CACHE_DIR,
            github_repo=Config.FLOWS_GITHUB_REPO,
            github_branch=Config.FLOWS_GITHUB_BRANCH,
            github_path=Config.FLOWS_GITHUB_PATH,
            github_token=Config.GITHUB_TOKEN,
        )
        self.session_manager = SessionManager(Config.SESSION_TIMEOUT_MINUTES)

        self._setup_commands()

    def _setup_commands(self) -> None:
        """Register slash commands."""

        @self.tree.command(
            name="clippy",
            description="Get help from PS1 Clippy",
        )
        async def clippy_command(interaction: discord.Interaction):
            """Main help menu command."""
            await self._start_flow(interaction, "menu")

        @self.tree.command(
            name="lockedout",
            description="Get help if you're locked out of PS1",
        )
        @app_commands.describe(user="Optional: Help another member (requires Helper role)")
        async def lockedout_command(
            interaction: discord.Interaction,
            user: Optional[discord.Member] = None,
        ):
            """Lockout help command."""
            target_user = user or interaction.user

            # Check permissions if helping someone else
            if user and user != interaction.user:
                if not self._has_helper_role(interaction.user):
                    await interaction.response.send_message(
                        f"You need the **{Config.HELPER_ROLE}** role to help others.",
                        ephemeral=True,
                    )
                    return

            await self._start_flow(
                interaction,
                "lockedout",
                target_user=target_user,
                triggered_by=interaction.user if user else None,
            )

        @self.tree.command(
            name="clippy-admin",
            description="Admin commands for PS1 Clippy",
        )
        @app_commands.describe(
            action="Admin action to perform",
            source="For reload: where to load from (github, cache, local, or owner/repo for fork)",
            branch="For reload with github/fork: branch name",
        )
        @app_commands.choices(
            action=[
                app_commands.Choice(name="preview", value="preview"),
                app_commands.Choice(name="reload", value="reload"),
                app_commands.Choice(name="status", value="status"),
                app_commands.Choice(name="check", value="check"),
                app_commands.Choice(name="sessions", value="sessions"),
            ]
        )
        async def admin_command(
            interaction: discord.Interaction,
            action: str,
            source: str | None = None,
            branch: str | None = None,
        ):
            """Admin commands."""
            if not self._has_helper_role(interaction.user):
                await interaction.response.send_message(
                    f"You need the **{Config.HELPER_ROLE}** role to use admin commands.",
                    ephemeral=True,
                )
                return

            if action == "preview":
                await self._admin_preview(interaction)
            elif action == "reload":
                await self._admin_reload(interaction, source, branch)
            elif action == "status":
                await self._admin_status(interaction)
            elif action == "check":
                await self._admin_check(interaction)
            elif action == "sessions":
                await self._admin_sessions(interaction)

    def _has_helper_role(self, user: discord.User | discord.Member) -> bool:
        """Check if user has the helper role."""
        if not isinstance(user, discord.Member):
            return False
        return any(
            role.name == Config.HELPER_ROLE or str(role.id) == Config.HELPER_ROLE
            for role in user.roles
        )

    async def on_ready(self) -> None:
        """Called when bot is ready."""
        logger.info(f"Logged in as {self.user}")

        # Sync commands to guild
        guild = discord.Object(id=Config.GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)
        logger.info("Commands synced")

        # Start session cleanup
        await self.session_manager.start_cleanup_loop()

    async def on_message(self, message: discord.Message) -> None:
        """Handle DM messages."""
        # Ignore bots
        if message.author.bot:
            return

        # Only respond to DMs
        if not isinstance(message.channel, discord.DMChannel):
            return

        user_id = message.author.id

        # Check for existing session
        session = self.session_manager.get_session(user_id)
        if session:
            # Session exists, but user sent a message instead of clicking button
            # Just remind them to use the buttons
            return

        # No session - try to match a flow by keyword
        flow = self.flow_engine.get_flow_for_dm_keyword(message.content)
        if flow:
            # Start that flow
            session = self.session_manager.create_session(
                user_id=user_id,
                flow_name=flow.metadata.name,
                dm_channel_id=message.channel.id,
            )
            await self._send_node(message.channel, session)
        else:
            # No keyword match - show the menu
            menu_flow = self.flow_engine.get_menu_flow()
            if menu_flow:
                session = self.session_manager.create_session(
                    user_id=user_id,
                    flow_name=menu_flow.metadata.name,
                    dm_channel_id=message.channel.id,
                )
                await self._send_node(message.channel, session)
            else:
                # No menu flow configured
                await message.channel.send(
                    "Hi! I'm PS1 Clippy. Use `/clippy` in the PS1 Discord server to get help!"
                )

    async def _start_flow(
        self,
        interaction: discord.Interaction,
        flow_name: str,
        target_user: Optional[discord.User | discord.Member] = None,
        triggered_by: Optional[discord.User | discord.Member] = None,
    ) -> None:
        """Start a flow for a user."""
        target = target_user or interaction.user
        user_id = target.id

        # Check for existing session
        existing = self.session_manager.get_session(user_id)
        if existing:
            # Ask if they want to restart
            await self._handle_existing_session(interaction, existing, target)
            return

        # Check if we can DM the user
        try:
            dm_channel = await target.create_dm()
        except discord.Forbidden:
            await interaction.response.send_message(
                f"I can't send DMs to {target.mention}. "
                "Please enable DMs from server members and try again, "
                "or DM me directly!",
                ephemeral=True,
            )
            return

        # Get the flow
        flow = self.flow_engine.get_flow(flow_name)
        if not flow:
            await interaction.response.send_message(
                f"Sorry, I couldn't find the help flow. Please try again later.",
                ephemeral=True,
            )
            logger.error(f"Flow not found: {flow_name}")
            return

        # Create session
        session = self.session_manager.create_session(
            user_id=user_id,
            flow_name=flow_name,
            dm_channel_id=dm_channel.id,
            triggered_by=triggered_by.id if triggered_by else None,
        )

        # Send public acknowledgment
        if triggered_by and target != interaction.user:
            await interaction.response.send_message(
                f"📎 I'm here to help {target.mention}! Check your DMs.",
            )
        else:
            await interaction.response.send_message(
                f"📎 I'm here to help you {target.mention}! Check your DMs.",
            )

        # Send first node via DM
        await self._send_node(dm_channel, session)

    async def _handle_existing_session(
        self,
        interaction: discord.Interaction,
        session: UserSession,
        target: discord.User | discord.Member,
    ) -> None:
        """Handle when user already has an active session."""

        async def restart(inter: discord.Interaction):
            self.session_manager.end_session(target.id)
            # Re-run the start flow
            await inter.response.defer()
            await self._start_flow(inter, session.flow_name, target)

        async def continue_session(inter: discord.Interaction):
            await inter.response.send_message(
                "Continuing your existing session. Check your DMs!",
                ephemeral=True,
            )
            # Resend current node
            try:
                dm_channel = await target.create_dm()
                await self._send_node(dm_channel, session)
            except discord.Forbidden:
                pass

        view = RestartConfirmView(restart, continue_session)
        await interaction.response.send_message(
            f"You already have an active help session. What would you like to do?",
            view=view,
            ephemeral=True,
        )

    async def _send_node(
        self,
        channel: discord.DMChannel | discord.TextChannel,
        session: UserSession,
    ) -> None:
        """Send a flow node to the user."""
        flow = self.flow_engine.get_flow(session.flow_name)
        if not flow:
            await channel.send("Sorry, something went wrong. Please try again.")
            self.session_manager.end_session(session.user_id)
            return

        node = flow.get_node(session.current_node)
        if not node:
            await channel.send("Sorry, something went wrong. Please try again.")
            self.session_manager.end_session(session.user_id)
            return

        # Check for end action
        if node.action == ActionType.END:
            await channel.send(node.message)
            self.session_manager.end_session(session.user_id)
            return

        # Create view with buttons
        view = FlowView(
            node=node,
            button_callback=lambda i, b: self._handle_button(i, b, session),
            back_callback=lambda i: self._handle_back(i, session) if session.history else None,
            restart_callback=lambda i: self._handle_restart(i, session),
            can_go_back=len(session.history) > 0,
        )

        # Add visual separator before the message
        separator = "━━━━━━━━━━━━━━━━━━━━━━━━"
        message_with_separator = f"{separator}\n{node.message}"

        # Send message with optional embed
        embed = create_embed(node)
        if embed:
            await channel.send(message_with_separator, embed=embed, view=view)
        else:
            await channel.send(message_with_separator, view=view)

    async def _handle_button(
        self,
        interaction: discord.Interaction,
        button: Button,
        session: UserSession,
    ) -> None:
        """Handle a flow button click."""
        session.touch()

        # Check for special actions
        if button.action == ActionType.CREATE_FORUM_POST:
            await self._create_forum_post(interaction, session)

        # Navigate to next node
        target_flow, target_node = self.flow_engine.get_next_target(button.next)

        if target_flow:
            # Switch to different flow
            new_flow = self.flow_engine.get_flow(target_flow)
            if new_flow:
                session.switch_flow(target_flow, target_node)
            else:
                await interaction.response.send_message(
                    "Sorry, I couldn't find that help section.",
                    ephemeral=True,
                )
                return
        else:
            # Same flow, different node
            session.go_to_node(target_node)

        # Update the old message to show what was selected and remove buttons
        old_content = interaction.message.content
        selected_text = f"\n\n✓ **You selected:** {button.label}"
        await interaction.response.edit_message(
            content=old_content + selected_text,
            embed=interaction.message.embeds[0] if interaction.message.embeds else None,
            view=None,  # Remove buttons
        )

        # Send new node as a new message
        await self._send_node(interaction.channel, session)

    async def _handle_back(
        self,
        interaction: discord.Interaction,
        session: UserSession,
    ) -> None:
        """Handle back button."""
        previous = session.go_back()
        if previous:
            # Update the old message to show back was selected and remove buttons
            old_content = interaction.message.content
            selected_text = "\n\n↩ **You went back**"
            await interaction.response.edit_message(
                content=old_content + selected_text,
                embed=interaction.message.embeds[0] if interaction.message.embeds else None,
                view=None,  # Remove buttons
            )
            await self._send_node(interaction.channel, session)
        else:
            await interaction.response.send_message(
                "You're already at the beginning!",
                ephemeral=True,
            )

    async def _handle_restart(
        self,
        interaction: discord.Interaction,
        session: UserSession,
    ) -> None:
        """Handle restart button."""
        flow_name = session.flow_name
        self.session_manager.end_session(session.user_id)

        # Create new session
        new_session = self.session_manager.create_session(
            user_id=session.user_id,
            flow_name=flow_name,
            dm_channel_id=interaction.channel.id,
        )

        # Update the old message to show restart was selected and remove buttons
        old_content = interaction.message.content
        selected_text = "\n\n🔄 **You restarted the flow**"
        await interaction.response.edit_message(
            content=old_content + selected_text,
            embed=interaction.message.embeds[0] if interaction.message.embeds else None,
            view=None,  # Remove buttons
        )

        await self._send_node(interaction.channel, new_session)

    async def _create_forum_post(
        self,
        interaction: discord.Interaction,
        session: UserSession,
    ) -> None:
        """Create a forum post in #help-me for the user."""
        if not Config.HELP_CHANNEL_ID:
            logger.warning("HELP_CHANNEL_ID not configured, skipping forum post")
            return

        try:
            channel = self.get_channel(Config.HELP_CHANNEL_ID)
            if not channel or not isinstance(channel, discord.ForumChannel):
                logger.error(f"Help channel {Config.HELP_CHANNEL_ID} is not a forum channel")
                return

            user = await self.fetch_user(session.user_id)
            path_summary = " → ".join(session.path_taken[-5:])  # Last 5 steps

            thread, message = await channel.create_thread(
                name=f"Help request from {user.display_name}",
                content=(
                    f"**User:** {user.mention}\n"
                    f"**Flow:** {session.flow_name}\n"
                    f"**Path taken:** {path_summary}\n\n"
                    f"This user needs human assistance. Please help them out!"
                ),
            )

            # Notify user
            await interaction.channel.send(
                f"I've created a help request for you: {thread.jump_url}\n"
                "A human will follow up with you there!"
            )

        except Exception as e:
            logger.error(f"Failed to create forum post: {e}")

    async def _admin_preview(self, interaction: discord.Interaction) -> None:
        """Preview flow diagrams."""
        flows = self.flow_engine.list_flows()
        if not flows:
            await interaction.response.send_message("No flows loaded.", ephemeral=True)
            return

        # Generate Mermaid for first flow (could add flow selection)
        flow = self.flow_engine.get_flow(flows[0])
        if not flow:
            await interaction.response.send_message("Error loading flow.", ephemeral=True)
            return

        mermaid = self.flow_engine.generate_mermaid(flow)
        await interaction.response.send_message(
            f"**Flow: {flow.metadata.name}**\n```mermaid\n{mermaid}\n```",
            ephemeral=True,
        )

    async def _admin_reload(
        self,
        interaction: discord.Interaction,
        source: str | None = None,
        branch: str | None = None,
    ) -> None:
        """Reload flows from various sources."""
        await interaction.response.defer(ephemeral=True)

        try:
            if source is None or source == "github":
                # Reload from configured GitHub repo (or local if not configured)
                if Config.FLOWS_GITHUB_REPO:
                    flow_source, count, names = self.flow_engine.reload_from_github(
                        branch=branch
                    )
                else:
                    flow_source, count, names = self.flow_engine.reload_from_local()

            elif source == "cache":
                # Reload from local cache (useful for testing edits)
                flow_source, count, names = self.flow_engine.reload_from_cache()

            elif source == "local":
                # Force reload from local flows/ directory
                flow_source, count, names = self.flow_engine.reload_from_local()

            elif source == "clear":
                # Clear any override and reload from main source
                flow_source, count, names = self.flow_engine.clear_override()

            elif "/" in source:
                # Assume it's a repo (owner/repo format) - load as temporary override
                flow_source, count, names = self.flow_engine.reload_from_override(
                    repo=source,
                    branch=branch or "main",
                )

            else:
                await interaction.followup.send(
                    f"Unknown source: `{source}`\n\n"
                    "**Valid options:**\n"
                    "• `github` - Reload from configured GitHub repo\n"
                    "• `cache` - Reload from local cache (no fetch)\n"
                    "• `local` - Reload from local flows/ directory\n"
                    "• `clear` - Clear override, reload from main source\n"
                    "• `owner/repo` - Load from a fork (temporary override)",
                    ephemeral=True,
                )
                return

            # Build response message
            override_warning = ""
            if flow_source.source_type == "github_override":
                override_warning = "\n⚠️ **This is a temporary override** - will reset on bot restart"

            await interaction.followup.send(
                f"✓ **Loaded {count} flows from {flow_source}**\n"
                f"Flows: {', '.join(names)}"
                f"{override_warning}",
                ephemeral=True,
            )

        except Exception as e:
            logger.error(f"Failed to reload flows: {e}")
            await interaction.followup.send(
                f"Failed to reload flows: {e}",
                ephemeral=True,
            )

    async def _admin_status(self, interaction: discord.Interaction) -> None:
        """Show current flows source status."""
        source = self.flow_engine.current_source
        flows = self.flow_engine.list_flows()

        status_lines = [
            f"**Source:** {source}",
            f"**Flows loaded:** {len(flows)}",
            f"**Flow names:** {', '.join(flows)}",
        ]

        if source.source_type == "github_override":
            status_lines.append("\n⚠️ Running with temporary override")

        if Config.FLOWS_GITHUB_REPO:
            status_lines.append(f"\n**Configured repo:** {Config.FLOWS_GITHUB_REPO}")

        await interaction.response.send_message(
            "\n".join(status_lines),
            ephemeral=True,
        )

    async def _admin_check(self, interaction: discord.Interaction) -> None:
        """Check if updates are available in the remote repo."""
        await interaction.response.defer(ephemeral=True)

        source = self.flow_engine.current_source

        if source.source_type != "github":
            await interaction.followup.send(
                "Updates can only be checked when using a GitHub source.\n"
                f"Current source: {source}",
                ephemeral=True,
            )
            return

        has_updates, remote_sha = self.flow_engine.check_for_updates()

        if has_updates:
            current_sha = source.commit_sha[:7] if source.commit_sha else "unknown"
            remote_sha_short = remote_sha[:7] if remote_sha else "unknown"
            await interaction.followup.send(
                f"📦 **Updates available!**\n"
                f"Current: `{current_sha}`\n"
                f"Remote: `{remote_sha_short}`\n\n"
                f"Run `/clippy-admin reload` to apply updates.",
                ephemeral=True,
            )
        else:
            await interaction.followup.send(
                f"✓ **Up to date**\n"
                f"Current: `{source.commit_sha[:7] if source.commit_sha else 'unknown'}`",
                ephemeral=True,
            )

    async def _admin_sessions(self, interaction: discord.Interaction) -> None:
        """List active sessions."""
        sessions = self.session_manager.get_all_sessions()
        if not sessions:
            await interaction.response.send_message("No active sessions.", ephemeral=True)
            return

        lines = []
        for s in sessions:
            lines.append(
                f"• User {s.user_id}: {s.flow_name}/{s.current_node} "
                f"(last activity: {s.last_activity.strftime('%H:%M')})"
            )

        await interaction.response.send_message(
            f"**Active sessions ({len(sessions)}):**\n" + "\n".join(lines),
            ephemeral=True,
        )
