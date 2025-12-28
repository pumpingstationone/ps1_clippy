"""GitHub-based flows loader with local caching."""

import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class FlowsSource:
    """Information about the current flows source."""

    source_type: str  # "local", "github", "github_override"
    repo: str | None = None
    branch: str | None = None
    commit_sha: str | None = None
    path: Path | None = None

    def __str__(self) -> str:
        if self.source_type == "local":
            return f"local ({self.path})"
        elif self.source_type == "github":
            short_sha = self.commit_sha[:7] if self.commit_sha else "unknown"
            return f"{self.repo}@{self.branch} ({short_sha})"
        elif self.source_type == "github_override":
            short_sha = self.commit_sha[:7] if self.commit_sha else "unknown"
            return f"{self.repo}@{self.branch} ({short_sha}) [temporary override]"
        return self.source_type


class FlowsLoader:
    """Handles loading flows from GitHub repositories with local caching."""

    def __init__(
        self,
        local_flows_dir: Path,
        cache_dir: Path,
        default_repo: str = "",
        default_branch: str = "main",
        default_path: str = "flows",
        github_token: str = "",
    ):
        self.local_flows_dir = local_flows_dir
        self.cache_dir = cache_dir
        self.default_repo = default_repo
        self.default_branch = default_branch
        self.default_path = default_path
        self.github_token = github_token

        # Track current source
        self._current_source: FlowsSource | None = None
        self._override_source: FlowsSource | None = None

        # Ensure cache directory exists
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    @property
    def current_source(self) -> FlowsSource:
        """Get the current flows source info."""
        if self._override_source:
            return self._override_source
        if self._current_source:
            return self._current_source
        return FlowsSource(source_type="unknown")

    def get_flows_directory(self) -> Path:
        """Get the directory containing the current flows."""
        if self._override_source and self._override_source.path:
            return self._override_source.path
        if self._current_source and self._current_source.path:
            return self._current_source.path
        return self.local_flows_dir

    def _build_repo_url(self, repo: str) -> str:
        """Build the git URL for a repo, with token if available."""
        if self.github_token:
            return f"https://{self.github_token}@github.com/{repo}.git"
        return f"https://github.com/{repo}.git"

    def _get_commit_sha(self, repo_path: Path) -> str | None:
        """Get the current commit SHA from a git repo."""
        try:
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                check=True,
            )
            return result.stdout.strip()
        except subprocess.CalledProcessError:
            return None

    def _get_remote_sha(self, repo: str, branch: str) -> str | None:
        """Get the latest commit SHA from remote without cloning."""
        try:
            url = self._build_repo_url(repo)
            result = subprocess.run(
                ["git", "ls-remote", url, f"refs/heads/{branch}"],
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            )
            if result.stdout:
                return result.stdout.split()[0]
            return None
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            logger.warning(f"Failed to get remote SHA for {repo}@{branch}: {e}")
            return None

    def _clone_repo(self, repo: str, branch: str, target_dir: Path) -> bool:
        """Clone a repo to target directory. Returns True on success."""
        url = self._build_repo_url(repo)

        # Remove existing directory if present
        if target_dir.exists():
            shutil.rmtree(target_dir)

        try:
            subprocess.run(
                [
                    "git",
                    "clone",
                    "--depth",
                    "1",
                    "--branch",
                    branch,
                    url,
                    str(target_dir),
                ],
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
            )
            logger.info(f"Cloned {repo}@{branch} to {target_dir}")
            return True
        except subprocess.CalledProcessError as e:
            logger.error(f"Failed to clone {repo}@{branch}: {e.stderr}")
            return False
        except subprocess.TimeoutExpired:
            logger.error(f"Timeout cloning {repo}@{branch}")
            return False

    def _pull_repo(self, repo_path: Path) -> bool:
        """Pull latest changes in a repo. Returns True on success."""
        try:
            subprocess.run(
                ["git", "pull", "--ff-only"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
            )
            logger.info(f"Pulled latest changes in {repo_path}")
            return True
        except subprocess.CalledProcessError as e:
            logger.error(f"Failed to pull: {e.stderr}")
            return False
        except subprocess.TimeoutExpired:
            logger.error(f"Timeout pulling in {repo_path}")
            return False

    def load_from_local(self) -> FlowsSource:
        """Load flows from local directory (fallback/default)."""
        self._current_source = FlowsSource(
            source_type="local",
            path=self.local_flows_dir,
        )
        self._override_source = None
        logger.info(f"Using local flows from {self.local_flows_dir}")
        return self._current_source

    def load_from_github(
        self,
        repo: str | None = None,
        branch: str | None = None,
        flows_path: str | None = None,
    ) -> FlowsSource:
        """
        Load flows from GitHub repository.

        Args:
            repo: GitHub repo in owner/repo format. Uses default if not specified.
            branch: Branch name. Uses default if not specified.
            flows_path: Path within repo where flows are. Uses default if not specified.

        Returns:
            FlowsSource with info about what was loaded.

        Raises:
            ValueError: If no repo is configured or specified.
            RuntimeError: If clone/pull fails.
        """
        repo = repo or self.default_repo
        branch = branch or self.default_branch
        flows_path = flows_path or self.default_path

        if not repo:
            raise ValueError("No GitHub repo configured or specified")

        # Determine cache location for this repo/branch
        safe_repo_name = repo.replace("/", "_")
        cache_path = self.cache_dir / f"{safe_repo_name}_{branch}"

        # Clone or pull
        if cache_path.exists() and (cache_path / ".git").exists():
            # Check if it's the same repo/branch, otherwise re-clone
            if not self._pull_repo(cache_path):
                # Pull failed, try fresh clone
                if not self._clone_repo(repo, branch, cache_path):
                    raise RuntimeError(f"Failed to update flows from {repo}@{branch}")
        else:
            if not self._clone_repo(repo, branch, cache_path):
                raise RuntimeError(f"Failed to clone flows from {repo}@{branch}")

        # Get the flows directory within the cloned repo
        flows_dir = cache_path / flows_path
        if not flows_dir.exists():
            raise RuntimeError(
                f"Flows path '{flows_path}' not found in {repo}@{branch}"
            )

        commit_sha = self._get_commit_sha(cache_path)

        self._current_source = FlowsSource(
            source_type="github",
            repo=repo,
            branch=branch,
            commit_sha=commit_sha,
            path=flows_dir,
        )
        self._override_source = None

        logger.info(f"Loaded flows from {self._current_source}")
        return self._current_source

    def load_override(
        self,
        repo: str,
        branch: str = "main",
        flows_path: str | None = None,
    ) -> FlowsSource:
        """
        Load a temporary override from a different repo/branch.
        This won't persist through a restart.

        Args:
            repo: GitHub repo in owner/repo format.
            branch: Branch name.
            flows_path: Path within repo where flows are.

        Returns:
            FlowsSource with info about the override.
        """
        flows_path = flows_path or self.default_path

        # Use a separate cache location for overrides
        safe_repo_name = repo.replace("/", "_")
        cache_path = self.cache_dir / f"override_{safe_repo_name}_{branch}"

        if not self._clone_repo(repo, branch, cache_path):
            raise RuntimeError(f"Failed to clone override from {repo}@{branch}")

        flows_dir = cache_path / flows_path
        if not flows_dir.exists():
            raise RuntimeError(
                f"Flows path '{flows_path}' not found in {repo}@{branch}"
            )

        commit_sha = self._get_commit_sha(cache_path)

        self._override_source = FlowsSource(
            source_type="github_override",
            repo=repo,
            branch=branch,
            commit_sha=commit_sha,
            path=flows_dir,
        )

        logger.info(f"Applied temporary override: {self._override_source}")
        return self._override_source

    def clear_override(self) -> None:
        """Clear any temporary override, reverting to the main source."""
        if self._override_source:
            logger.info(f"Cleared override: {self._override_source}")
            self._override_source = None

    def reload_from_cache(self) -> FlowsSource:
        """
        Reload from the local cache without fetching from GitHub.
        Useful for testing local edits to cached files.
        """
        if self._current_source and self._current_source.source_type == "github":
            # Just clear override and use existing cache
            self._override_source = None
            logger.info(f"Reloaded from cache: {self._current_source}")
            return self._current_source
        else:
            # Fall back to local
            return self.load_from_local()

    def check_for_updates(self) -> tuple[bool, str | None]:
        """
        Check if there are updates available in the remote repo.

        Returns:
            Tuple of (has_updates, remote_sha).
        """
        if not self._current_source or self._current_source.source_type != "github":
            return False, None

        repo = self._current_source.repo
        branch = self._current_source.branch

        if not repo or not branch:
            return False, None

        remote_sha = self._get_remote_sha(repo, branch)
        if not remote_sha:
            return False, None

        has_updates = remote_sha != self._current_source.commit_sha
        return has_updates, remote_sha

    def initialize(self) -> FlowsSource:
        """
        Initialize the loader on bot startup.
        If a GitHub repo is configured, load from there. Otherwise use local.
        """
        if self.default_repo:
            try:
                return self.load_from_github()
            except Exception as e:
                logger.error(f"Failed to load from GitHub, falling back to local: {e}")
                return self.load_from_local()
        else:
            return self.load_from_local()
