from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def format_port_binding(host_ip: str, host_port: str, container_port: str) -> str:
    clean_ip = host_ip.strip().strip("[]") or "0.0.0.0"
    formatted_ip = f"[{clean_ip}]" if ":" in clean_ip else clean_ip
    return f"{formatted_ip}:{host_port.strip()}->{container_port.strip()}"


@dataclass
class ContainerInfo:
    id: str
    service: str
    image: str
    state: str
    started_at: str
    networks: dict[str, str]
    published_ports: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class InventorySnapshot:
    host: str
    compose_project: str
    collected_at: str
    source: str
    containers: list[ContainerInfo]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class NetworkCheckResult:
    network_table: dict[str, list[str]]
    is_compliant: bool
    status_message: str
    violations: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class HttpCheckItem:
    attempt: int
    url: str
    status_code: int | None
    elapsed_seconds: float | None
    body_preview: str
    visits: int | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class HttpCheckReport:
    checks: list[HttpCheckItem]
    chain_confirmed: bool
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ComparisonResult:
    is_match: bool
    total_cli: int
    total_api: int
    matched_ids: list[str]
    only_in_cli: list[str]
    only_in_api: list[str]
    differences: list[str]
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ServiceStatesSnapshot:
    timestamp: str
    states: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)