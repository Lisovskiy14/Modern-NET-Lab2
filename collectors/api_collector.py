from typing import Any

import docker
from docker.errors import DockerException, NotFound
from docker.models.containers import Container

from collectors.base import DockerAPIError, DockerCollector
from config import AppConfig
from models import (
    ContainerInfo,
    InventorySnapshot,
    ServiceStatesSnapshot,
    format_port_binding,
    utc_now_iso,
) 


class DockerApiCollector(DockerCollector):

    def __init__(self, config: AppConfig) -> None:
        super().__init__(config)
        self._session_client: docker.DockerClient | None = None
        self._cached_containers: list[Container] | None = None
        self._known_services: set[str] = set()

    @property
    def source_name(self) -> str:
        return "api"

    def __enter__(self) -> "DockerApiCollector":
        self._session_client = self._create_client()
        self._cached_containers = None
        self._known_services.clear()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        if self._session_client is not None:
            self._session_client.close()
            self._session_client = None
        self._cached_containers = None
        self._known_services.clear()

    def _create_client(self) -> docker.DockerClient:
        base_url = f"ssh://{self.config.ssh_alias}:{self.config.ssh_port}"
        try:
            return docker.DockerClient(
                base_url=base_url,
                timeout=self.config.ssh_timeout,
                use_ssh_client=True,
            )
        except (DockerException, OSError) as exc:
            raise DockerAPIError(
                f"Failed to connect to Docker Engine API via {base_url}: {exc}"
            ) from exc

    def _list_project_containers(self, client: docker.DockerClient) -> list[Container]:
        return client.containers.list(
            all=True,
            filters={"label": f"com.docker.compose.project={self.config.compose_project}"},
        )

    def _extract_networks(self, raw_networks: dict[str, Any]) -> dict[str, str]:
        return {
            net_name: (net_data or {}).get("IPAddress", "")
            for net_name, net_data in raw_networks.items()
        }

    def _extract_ports(self, raw_ports: dict[str, Any]) -> list[str]:
        ports: list[str] = []
        for container_port, bindings in raw_ports.items():
            if not bindings:
                continue
            for binding in bindings:
                host_ip = binding.get("HostIp", "")
                host_port = binding.get("HostPort", "")
                if host_port:
                    ports.append(format_port_binding(host_ip, host_port, container_port))
        return ports

    def _read_status(self, container: Container) -> tuple[str, str]:
        service = container.labels.get("com.docker.compose.service", container.name)
        status = (container.attrs.get("State") or {}).get("Status", container.status)
        return service, status

    def collect(self) -> InventorySnapshot:
        client = self._create_client()
        containers_data: list[ContainerInfo] = []

        try:
            host = client.info().get("Name") or self.config.ssh_host

            containers = client.containers.list(
                all=True,
                filters={"label": f"com.docker.compose.project={self.config.compose_project}"},
            )

            for container in containers:
                attrs = container.attrs
                network_settings = attrs.get("NetworkSettings") or {}

                containers_data.append(
                    ContainerInfo(
                        id=container.id,
                        service=container.labels.get("com.docker.compose.service", ""),
                        image=(attrs.get("Config") or {}).get("Image", ""),
                        state=(attrs.get("State") or {}).get("Status", ""),
                        started_at=(attrs.get("State") or {}).get("StartedAt", ""),
                        networks=self._extract_networks(
                            network_settings.get("Networks") or {}
                        ),
                        published_ports=self._extract_ports(
                            network_settings.get("Ports") or {}
                        ),
                    )
                )
        except (DockerException, OSError) as exc:
            raise DockerAPIError(f"Failed to query Docker containers via API: {exc}") from exc
        finally:
            client.close()

        return self._build_snapshot(host=host, containers=containers_data)

    def poll_states(self) -> ServiceStatesSnapshot:
        client = self._session_client or self._create_client()
        owns_client = self._session_client is None

        try:
            if self._cached_containers is None:
                containers = self._list_project_containers(client)
                states = dict(self._read_status(c) for c in containers)
                if not owns_client:
                    self._cached_containers = containers
                    self._known_services.update(states.keys())
            else:
                states = {}
                needs_refresh = False

                for container in self._cached_containers:
                    try:
                        container.reload()
                        service, status = self._read_status(container)
                        states[service] = status
                    except NotFound:
                        needs_refresh = True
                
                if needs_refresh or not self._known_services.issubset(states.keys()):
                    self._cached_containers = self._list_project_containers(client)
                    states = dict(self._read_status(c) for c in self._cached_containers)
                    self._known_services.update(states.keys())

            return ServiceStatesSnapshot(
                timestamp=utc_now_iso(),
                states=states,
            )
        except (DockerException, OSError) as exc:
            raise DockerAPIError(f"Failed to poll container states via API: {exc}") from exc
        finally:
            if owns_client:
                client.close()