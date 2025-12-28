"""Data models for flow engine."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class ButtonStyle(Enum):
    """Discord button styles."""

    PRIMARY = "primary"  # Blurple
    SECONDARY = "secondary"  # Gray
    SUCCESS = "success"  # Green
    DANGER = "danger"  # Red
    LINK = "link"  # Link button (not used in flows)


class ActionType(Enum):
    """Special actions that can be triggered by nodes."""

    END = "end"  # End the session
    ESCALATE = "escalate"  # Mark for escalation
    CREATE_FORUM_POST = "create_forum_post"  # Create a post in #help-me
    LOG = "log"  # Log a custom message


@dataclass
class Embed:
    """Discord embed configuration."""

    title: str
    description: str = ""
    url: Optional[str] = None
    color: int = 0x5865F2  # Discord blurple default


@dataclass
class Button:
    """Flow button configuration."""

    label: str
    next: str  # Node ID to go to, or "flow:flowname" to switch flows
    style: ButtonStyle = ButtonStyle.PRIMARY
    action: Optional[ActionType] = None


@dataclass
class Node:
    """A single node in the flow decision tree."""

    id: str
    message: str
    buttons: list[Button] = field(default_factory=list)
    embed: Optional[Embed] = None
    action: Optional[ActionType] = None


@dataclass
class FlowMetadata:
    """Metadata about a flow."""

    name: str
    description: str
    version: str
    trigger_command: Optional[str] = None
    trigger_dm_keywords: list[str] = field(default_factory=list)


@dataclass
class Flow:
    """A complete decision tree flow."""

    metadata: FlowMetadata
    nodes: dict[str, Node] = field(default_factory=dict)
    start_node: str = "start"

    def get_node(self, node_id: str) -> Optional[Node]:
        """Get a node by ID."""
        return self.nodes.get(node_id)
