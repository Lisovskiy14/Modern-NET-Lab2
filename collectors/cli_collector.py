import socket

import paramiko

from collectors.base import DockerCollector, RemoteCommandError, SSHConnectionError
from models import ContainerInfo, InventorySnapshot, format_port_binding


class DockerCliCollector(DockerCollector):

    @property
    def source_name(self) -> str:
        return "cli"

    def _connect(self) -> paramiko.SSHClient:
        client = paramiko.SSHClient()
        client.load_system_host_keys()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        try:
            client.connect(
                hostname=self.config.ssh_host,
                port=self.config.ssh_port,
                username=self.config.ssh_user,
                key_filename=self.config.ssh_key_path,
                timeout=self.config.ssh_timeout,
                banner_timeout=self.config.ssh_timeout,
                auth_timeout=self.config.ssh_timeout,
                look_for_keys=False,
                allow_agent=False,
            )
            return client
        except (paramiko.SSHException, socket.timeout, TimeoutError, OSError) as exc:
            raise SSHConnectionError(
                f"Cannot connect via SSH to {self.config.ssh_user}@"
                f"{self.config.ssh_host}:{self.config.ssh_port}: {exc}"
            ) from exc

    def _exec(self, ssh: paramiko.SSHClient, command: str) -> str:
        _, stdout, stderr = ssh.exec_command(command, timeout=self.config.ssh_timeout)

        out_text = stdout.read().decode("utf-8", errors="replace").strip()
        err_text = stderr.read().decode("utf-8", errors="replace").strip()
        exit_code = stdout.channel.recv_exit_status()

        if exit_code != 0:
            raise RemoteCommandError(
                f"Command failed (exit code {exit_code}): {command}\nStderr: {err_text}"
            )
        return out_text

    def run_raw_command(self, command: str) -> str:
        ssh = self._connect()
        try:
            return self._exec(ssh, command)
        finally:
            ssh.close()

    def _parse_ports(self, port_output: str) -> list[str]:
        ports: list[str] = []
        for line in port_output.splitlines():
            line = line.strip()
            if "->" not in line:
                continue
            container_port, host_part = [part.strip() for part in line.split("->", maxsplit=1)]
            if ":" not in host_part:
                continue
            host_ip, host_port = host_part.rsplit(":", maxsplit=1)
            ports.append(format_port_binding(host_ip, host_port, container_port))
        return ports

    def collect(self) -> InventorySnapshot:
        ssh = self._connect()
        containers: list[ContainerInfo] = []

        try:
            host = self._exec(ssh, "hostname") or self.config.ssh_host

            ps_cmd = (
                f"docker ps -a --no-trunc "
                f"--filter label=com.docker.compose.project={self.config.compose_project} "
                f"--format '{{{{.ID}}}} {{{{.Image}}}} {{{{.State}}}}'"
            )
            ps_output = self._exec(ssh, ps_cmd)

            if not ps_output:
                return containers

            for line in ps_output.splitlines():
                parts = line.split()
                if len(parts) < 3:
                    continue

                container_id, image, state = parts[0], parts[1], parts[2]

                meta_cmd = (
                    "docker inspect --format "
                    '\'{{index .Config.Labels "com.docker.compose.service"}} {{.State.StartedAt}}\' '
                    f"{container_id}"
                )
                meta_parts = self._exec(ssh, meta_cmd).split(maxsplit=1)
                service = meta_parts[0] if len(meta_parts) > 0 else ""
                started_at = meta_parts[1] if len(meta_parts) > 1 else ""

                net_cmd = (
                    "docker inspect --format "
                    "'{{range $name, $network := .NetworkSettings.Networks}}"
                    "{{println $name $network.IPAddress}}{{end}}' "
                    f"{container_id}"
                )
                networks: dict[str, str] = {}
                for net_line in self._exec(ssh, net_cmd).splitlines():
                    net_parts = net_line.split()
                    if net_parts:
                        networks[net_parts[0]] = net_parts[1] if len(net_parts) > 1 else ""

                port_output = self._exec(ssh, f"docker port {container_id}")
                published_ports = self._parse_ports(port_output)

                containers.append(
                    ContainerInfo(
                        id=container_id,
                        service=service,
                        image=image,
                        state=state,
                        started_at=started_at,
                        networks=networks,
                        published_ports=published_ports,
                    )
                )
        finally:
            ssh.close()

        return self._build_snapshot(host=host, containers=containers)