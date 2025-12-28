"""YAML flow parser."""

import logging
from pathlib import Path
from typing import Optional

import yaml

from .models import (
    ActionType,
    Button,
    ButtonStyle,
    Embed,
    Flow,
    FlowMetadata,
    Node,
)

logger = logging.getLogger(__name__)


class FlowParseError(Exception):
    """Error parsing a flow file."""

    pass


class FlowValidationError(Exception):
    """Error validating a flow's structure."""

    pass


def parse_button_style(style_str: Optional[str]) -> ButtonStyle:
    """Parse button style from string."""
    if not style_str:
        return ButtonStyle.PRIMARY
    try:
        return ButtonStyle(style_str.lower())
    except ValueError:
        logger.warning(f"Unknown button style: {style_str}, using primary")
        return ButtonStyle.PRIMARY


def parse_action(action_str: Optional[str]) -> Optional[ActionType]:
    """Parse action type from string."""
    if not action_str:
        return None
    try:
        return ActionType(action_str.lower())
    except ValueError:
        logger.warning(f"Unknown action type: {action_str}")
        return None


def parse_embed(embed_data: Optional[dict]) -> Optional[Embed]:
    """Parse embed from YAML dict."""
    if not embed_data:
        return None

    # Handle color - can be hex string or int
    color = embed_data.get("color", 0x5865F2)
    if isinstance(color, str):
        color = int(color, 16) if color.startswith("0x") else int(color)

    return Embed(
        title=embed_data.get("title", ""),
        description=embed_data.get("description", ""),
        url=embed_data.get("url"),
        color=color,
    )


def parse_button(button_data: dict) -> Button:
    """Parse a button from YAML dict."""
    return Button(
        label=button_data["label"],
        next=button_data["next"],
        style=parse_button_style(button_data.get("style")),
        action=parse_action(button_data.get("action")),
    )


def parse_node(node_id: str, node_data: dict) -> Node:
    """Parse a node from YAML dict."""
    buttons = [parse_button(b) for b in node_data.get("buttons", [])]

    return Node(
        id=node_id,
        message=node_data.get("message", ""),
        buttons=buttons,
        embed=parse_embed(node_data.get("embed")),
        action=parse_action(node_data.get("action")),
    )


def parse_metadata(metadata_data: dict) -> FlowMetadata:
    """Parse flow metadata from YAML dict."""
    return FlowMetadata(
        name=metadata_data.get("name", "unknown"),
        description=metadata_data.get("description", ""),
        version=metadata_data.get("version", "1.0"),
        trigger_command=metadata_data.get("trigger_command"),
        trigger_dm_keywords=metadata_data.get("trigger_dm_keywords", []),
    )


def parse_flow(flow_path: Path) -> Flow:
    """Parse a flow from a YAML file."""
    try:
        with open(flow_path, "r") as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise FlowParseError(f"Invalid YAML in {flow_path}: {e}")
    except FileNotFoundError:
        raise FlowParseError(f"Flow file not found: {flow_path}")

    if not data:
        raise FlowParseError(f"Empty flow file: {flow_path}")

    # Parse metadata
    metadata = parse_metadata(data.get("metadata", {}))

    # Parse nodes
    nodes = {}
    nodes_data = data.get("nodes", {})
    for node_id, node_data in nodes_data.items():
        nodes[node_id] = parse_node(node_id, node_data)

    if "start" not in nodes:
        raise FlowParseError(f"Flow {flow_path} missing 'start' node")

    return Flow(
        metadata=metadata,
        nodes=nodes,
        start_node="start",
    )


def load_all_flows(flows_dir: Path) -> dict[str, Flow]:
    """Load all flows from a directory."""
    flows = {}

    if not flows_dir.exists():
        logger.warning(f"Flows directory does not exist: {flows_dir}")
        return flows

    for flow_path in flows_dir.glob("*.yaml"):
        try:
            flow = parse_flow(flow_path)
            flows[flow.metadata.name] = flow
            logger.info(f"Loaded flow: {flow.metadata.name} from {flow_path.name}")
        except FlowParseError as e:
            logger.error(f"Failed to load flow {flow_path}: {e}")

    return flows
