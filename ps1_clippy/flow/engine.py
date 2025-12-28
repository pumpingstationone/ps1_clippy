"""Flow execution engine."""

import logging
from pathlib import Path
from typing import Optional

from .models import ActionType, Flow, Node
from .parser import load_all_flows

logger = logging.getLogger(__name__)


class FlowEngine:
    """Manages flow loading and execution."""

    def __init__(self, flows_dir: Path):
        self.flows_dir = flows_dir
        self.flows: dict[str, Flow] = {}
        self.reload_flows()

    def reload_flows(self) -> None:
        """Reload all flows from disk."""
        self.flows = load_all_flows(self.flows_dir)
        logger.info(f"Loaded {len(self.flows)} flows")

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
