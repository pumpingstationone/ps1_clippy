"""Flow execution engine."""

import logging
from pathlib import Path
from typing import Optional

from .loader import FlowsLoader, FlowsSource
from .models import ActionType, Flow, Node
from .parser import load_all_flows, FlowValidationError

logger = logging.getLogger(__name__)


class FlowEngine:
    """Manages flow loading and execution."""

    def __init__(
        self,
        flows_dir: Path,
        cache_dir: Path | None = None,
        github_repo: str = "",
        github_branch: str = "main",
        github_path: str = "flows",
        github_token: str = "",
    ):
        self.flows_dir = flows_dir
        self.flows: dict[str, Flow] = {}

        # Initialize the loader
        self.loader = FlowsLoader(
            local_flows_dir=flows_dir,
            cache_dir=cache_dir or flows_dir.parent / ".flows_cache",
            default_repo=github_repo,
            default_branch=github_branch,
            default_path=github_path,
            github_token=github_token,
        )

        # Initialize and load flows
        self.loader.initialize()
        self.reload_flows()

    @property
    def current_source(self) -> FlowsSource:
        """Get info about the current flows source."""
        return self.loader.current_source

    def reload_flows(self) -> tuple[int, list[str]]:
        """
        Reload all flows from the current source.

        Returns:
            Tuple of (flow_count, list_of_flow_names).
        """
        flows_dir = self.loader.get_flows_directory()
        self.flows = load_all_flows(flows_dir)
        flow_names = list(self.flows.keys())
        logger.info(f"Loaded {len(self.flows)} flows: {flow_names}")
        return len(self.flows), flow_names

    def reload_from_github(
        self,
        repo: str | None = None,
        branch: str | None = None,
    ) -> tuple[FlowsSource, int, list[str]]:
        """
        Reload flows from GitHub (main configured repo or specified).

        Returns:
            Tuple of (source_info, flow_count, flow_names).
        """
        source = self.loader.load_from_github(repo=repo, branch=branch)
        count, names = self.reload_flows()
        return source, count, names

    def reload_from_override(
        self,
        repo: str,
        branch: str = "main",
    ) -> tuple[FlowsSource, int, list[str]]:
        """
        Load a temporary override from a different repo/branch.

        Returns:
            Tuple of (source_info, flow_count, flow_names).
        """
        source = self.loader.load_override(repo=repo, branch=branch)
        count, names = self.reload_flows()
        return source, count, names

    def reload_from_cache(self) -> tuple[FlowsSource, int, list[str]]:
        """
        Reload from local cache without fetching from GitHub.

        Returns:
            Tuple of (source_info, flow_count, flow_names).
        """
        source = self.loader.reload_from_cache()
        count, names = self.reload_flows()
        return source, count, names

    def reload_from_local(self) -> tuple[FlowsSource, int, list[str]]:
        """
        Reload from local flows directory (ignoring GitHub config).

        Returns:
            Tuple of (source_info, flow_count, flow_names).
        """
        source = self.loader.load_from_local()
        count, names = self.reload_flows()
        return source, count, names

    def clear_override(self) -> tuple[FlowsSource, int, list[str]]:
        """
        Clear any temporary override and reload from main source.

        Returns:
            Tuple of (source_info, flow_count, flow_names).
        """
        self.loader.clear_override()
        count, names = self.reload_flows()
        return self.loader.current_source, count, names

    def check_for_updates(self) -> tuple[bool, str | None]:
        """
        Check if there are updates available in the remote repo.

        Returns:
            Tuple of (has_updates, remote_sha).
        """
        return self.loader.check_for_updates()

    def get_flow(self, flow_name: str) -> Optional[Flow]:
        """Get a flow by name."""
        return self.flows.get(flow_name)

    def get_flow_for_command(self, command: str) -> Optional[Flow]:
        """Get a flow by its trigger command."""
        # Normalize command (remove leading slash)
        cmd = command.lstrip("/")
        for flow in self.flows.values():
            if flow.metadata.trigger_command:
                trigger = flow.metadata.trigger_command.lstrip("/")
                if trigger == cmd:
                    return flow
        return None

    def get_flow_for_dm_keyword(self, message: str) -> Optional[Flow]:
        """Find a flow that matches DM keywords in the message."""
        message_lower = message.lower()
        for flow in self.flows.values():
            for keyword in flow.metadata.trigger_dm_keywords:
                if keyword.lower() in message_lower:
                    return flow
        return None

    def get_menu_flow(self) -> Optional[Flow]:
        """Get the main menu flow."""
        return self.flows.get("menu")

    def list_flows(self) -> list[str]:
        """List all available flow names."""
        return list(self.flows.keys())

    def get_next_target(self, button_next: str) -> tuple[str, str]:
        """
        Parse a button's 'next' value.

        Returns (flow_name, node_id) tuple.
        If the target is in the same flow, flow_name will be empty string.
        """
        if button_next.startswith("flow:"):
            # Switching to another flow
            flow_name = button_next[5:]  # Remove "flow:" prefix
            return (flow_name, "start")
        else:
            # Same flow, different node
            return ("", button_next)

    def generate_mermaid(self, flow: Flow) -> str:
        """Generate a Mermaid diagram for a flow."""
        lines = ["graph TD"]

        for node_id, node in flow.nodes.items():
            # Node label (truncate long messages)
            label = node.message.split("\n")[0][:50]
            if len(node.message) > 50:
                label += "..."
            label = label.replace('"', "'")

            # Add node
            if node.action == ActionType.END:
                lines.append(f'    {node_id}["{label}"]:::endNode')
            elif node.action == ActionType.CREATE_FORUM_POST:
                lines.append(f'    {node_id}["{label}"]:::escalateNode')
            else:
                lines.append(f'    {node_id}["{label}"]')

            # Add edges for buttons
            for button in node.buttons:
                btn_label = button.label.replace('"', "'")
                target_flow, target_node = self.get_next_target(button.next)

                if target_flow:
                    # Link to another flow
                    lines.append(
                        f'    {node_id} -->|"{btn_label}"| {target_flow}[["Flow: {target_flow}"]]'
                    )
                else:
                    lines.append(f'    {node_id} -->|"{btn_label}"| {target_node}')

        # Add styling
        lines.append("")
        lines.append("    classDef endNode fill:#90EE90")
        lines.append("    classDef escalateNode fill:#FFB6C1")

        return "\n".join(lines)
