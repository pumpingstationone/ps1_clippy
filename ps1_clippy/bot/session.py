"""Session management for user flow interactions."""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class UserSession:
    """Tracks a user's progress through a flow."""

    user_id: int
    flow_name: str
    current_node: str
    history: list[str] = field(default_factory=list)  # Node history for back nav
    created_at: datetime = field(default_factory=datetime.now)
    last_activity: datetime = field(default_factory=datetime.now)
    dm_channel_id: Optional[int] = None
    triggered_by: Optional[int] = None  # User ID who triggered for this user
    path_taken: list[str] = field(default_factory=list)  # Full path for logging

    def touch(self) -> None:
        """Update last activity timestamp."""
        self.last_activity = datetime.now()

    def go_to_node(self, node_id: str) -> None:
        """Navigate to a new node, tracking history."""
        if self.current_node:
            self.history.append(self.current_node)
            self.path_taken.append(f"{self.current_node} -> {node_id}")
        self.current_node = node_id
        self.touch()

    def go_back(self) -> Optional[str]:
        """Go back to previous node. Returns the node ID or None if at start."""
        if self.history:
            self.current_node = self.history.pop()
            self.touch()
            return self.current_node
        return None

    def switch_flow(self, flow_name: str, start_node: str = "start") -> None:
        """Switch to a different flow."""
        self.path_taken.append(f"[switch to {flow_name}]")
        self.flow_name = flow_name
        self.current_node = start_node
        self.history.clear()
        self.touch()

    def is_expired(self, timeout_minutes: int) -> bool:
        """Check if session has expired."""
        expiry = self.last_activity + timedelta(minutes=timeout_minutes)
        return datetime.now() > expiry


class SessionManager:
    """Manages all active user sessions."""

    def __init__(self, timeout_minutes: int = 30):
        self.sessions: dict[int, UserSession] = {}
        self.timeout_minutes = timeout_minutes
        self._cleanup_task: Optional[asyncio.Task] = None

    def get_session(self, user_id: int) -> Optional[UserSession]:
        """Get a user's active session."""
        session = self.sessions.get(user_id)
        if session and session.is_expired(self.timeout_minutes):
            self.end_session(user_id)
            return None
        return session

    def create_session(
        self,
        user_id: int,
        flow_name: str,
        dm_channel_id: Optional[int] = None,
        triggered_by: Optional[int] = None,
    ) -> UserSession:
        """Create a new session for a user."""
        session = UserSession(
            user_id=user_id,
            flow_name=flow_name,
            current_node="start",
            dm_channel_id=dm_channel_id,
            triggered_by=triggered_by,
        )
        session.path_taken.append(f"[started {flow_name}]")
        self.sessions[user_id] = session
        logger.info(f"Created session for user {user_id} in flow {flow_name}")
        return session

    def end_session(self, user_id: int) -> Optional[UserSession]:
        """End a user's session, returning it for logging."""
        session = self.sessions.pop(user_id, None)
        if session:
            session.path_taken.append("[session ended]")
            logger.info(
                f"Ended session for user {user_id}. Path: {' -> '.join(session.path_taken)}"
            )
        return session

    def has_active_session(self, user_id: int) -> bool:
        """Check if a user has an active (non-expired) session."""
        return self.get_session(user_id) is not None

    async def start_cleanup_loop(self) -> None:
        """Start background task to clean up expired sessions."""
        if self._cleanup_task is not None:
            return

        async def cleanup_loop():
            while True:
                await asyncio.sleep(60)  # Check every minute
                self._cleanup_expired()

        self._cleanup_task = asyncio.create_task(cleanup_loop())

    def _cleanup_expired(self) -> None:
        """Remove expired sessions."""
        expired = [
            user_id
            for user_id, session in self.sessions.items()
            if session.is_expired(self.timeout_minutes)
        ]
        for user_id in expired:
            logger.info(f"Cleaning up expired session for user {user_id}")
            self.end_session(user_id)

    def get_all_sessions(self) -> list[UserSession]:
        """Get all active sessions (for admin purposes)."""
        return list(self.sessions.values())
