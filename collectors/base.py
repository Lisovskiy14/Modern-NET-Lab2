from abc import ABC, abstractmethod

from config import AppConfig
from models import ContainerInfo, InventorySnapshot, utc_now_iso


class CollectorError(Exception):
    """Base exception for all inventory collection failures."""


class SSHConnectionError(CollectorError):
    """Raised when the remote SSH host is unreachable or authentication fails."""


class RemoteCommandError(CollectorError):
    """Raised when a remote CLI command exits with a non-zero status code."""


class DockerAPIError(CollectorError):
    """Raised when querying Docker Engine API fails."""


class DockerCollector(ABC):

    def __init__(self, config: AppConfig) -> None:
        self.config = config

    @property
    @abstractmethod
    def source_name(self) -> str:
        """Short identifier of the collection source (e.g., 'cli' or 'api')."""

    @abstractmethod
    def collect(self) -> InventorySnapshot:
        """Collects and returns normalized information about project containers."""

    def _build_snapshot(
        self,
        host: str,
        containers: list[ContainerInfo],
    ) -> InventorySnapshot:
        sorted_containers = sorted(containers, key=lambda c: (c.service, c.id))
        return InventorySnapshot(
            host=host,
            compose_project=self.config.compose_project,
            collected_at=utc_now_iso(),
            source=self.source_name,
            containers=sorted_containers,
        )