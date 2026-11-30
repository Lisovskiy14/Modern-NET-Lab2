from collections import defaultdict

from models import InventorySnapshot, NetworkCheckResult


class NetworkValidator:

    def __init__(self, proxy_service: str = "proxy") -> None:
        self.proxy_service = proxy_service

    def build_network_table(self, snapshot: InventorySnapshot) -> dict[str, list[str]]:
        
        table: dict[str, list[str]] = defaultdict(list)

        for container in snapshot.containers:
            for net_name, ip_addr in container.networks.items():
                entry = f"{container.service} ({ip_addr})" if ip_addr else container.service
                table[net_name].append(entry)

        return {
            net_name: sorted(members)
            for net_name, members in sorted(table.items())
        }

    def validate(self, snapshot: InventorySnapshot) -> NetworkCheckResult:
        network_table = self.build_network_table(snapshot)
        violations: list[str] = []

        if not snapshot.containers:
            violations.append(
                f"Project '{snapshot.compose_project}' doesn't have any containers."
            )
        else:
            proxy_found = False

            for container in snapshot.containers:
                short_id = container.id[:12]
                has_ports = bool(container.published_ports)

                if container.service == self.proxy_service:
                    proxy_found = True
                    if not has_ports:
                        violations.append(
                            f"Web-proxy '{container.service}' ({short_id}) "
                            f"doesn't have a published port on the host."
                        )
                elif has_ports:
                    ports_str = ", ".join(sorted(container.published_ports))
                    violations.append(
                        f"Container '{container.service}' ({short_id}) has "
                        f"a prohibited binding of ports to the host: {ports_str}."
                    )

            if not proxy_found:
                violations.append(
                    f"Web-proxy service '{self.proxy_service}' is missing in the project."
                )

        is_compliant = len(violations) == 0
        status_message = (
            "Is compliant" if is_compliant else "Violations detected"
        )

        return NetworkCheckResult(
            network_table=network_table,
            is_compliant=is_compliant,
            status_message=status_message,
            violations=violations,
        )