"""External integration adapters (GitHub, browser, computer)."""

from app.integrations.browser import BrowserAdapter
from app.integrations.computer import ComputerAdapter
from app.integrations.github import GitHubAdapter

__all__ = ["BrowserAdapter", "ComputerAdapter", "GitHubAdapter"]
