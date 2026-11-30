from typing import Any

from models import ComparisonResult, ContainerInfo, InventorySnapshot


class InventoryComparator:

    def _normalize_container(self, container: ContainerInfo) -> dict[str, Any]:

        normalized_networks = {
            str(net_name).strip(): str(ip_addr).strip()
            for net_name, ip_addr in container.networks.items()
        }
        normalized_ports = {
            str(port).strip()
            for port in container.published_ports
            if str(port).strip()
        }

        return {
            "id": container.id.strip().lower(),
            "service": container.service.strip(),
            "image": container.image.strip(),
            "state": container.state.strip().lower(),
            "networks": normalized_networks,
            "published_ports": normalized_ports,
        }

    def _index_by_id(
        self,
        snapshot: InventorySnapshot,
    ) -> dict[str, dict[str, Any]]:
        
        return {
            normalized["id"]: normalized
            for normalized in (
                self._normalize_container(c) for c in snapshot.containers
            )
        }

    def compare(
        self,
        cli_snapshot: InventorySnapshot,
        api_snapshot: InventorySnapshot,
    ) -> ComparisonResult:
    
        cli_map = self._index_by_id(cli_snapshot)
        api_map = self._index_by_id(api_snapshot)

        cli_ids = set(cli_map.keys())
        api_ids = set(api_map.keys())

        only_in_cli = sorted(cli_ids - api_ids)
        only_in_api = sorted(api_ids - cli_ids)
        common_ids = sorted(cli_ids & api_ids)

        differences: list[str] = []

        for cid in only_in_cli:
            svc = cli_map[cid]["service"]
            differences.append(
                f"Container '{svc}' ({cid[:12]}) exists only in CLI-snapshot."
            )

        for cid in only_in_api:
            svc = api_map[cid]["service"]
            differences.append(
                f"Container '{svc}' ({cid[:12]}) exists only in API-snapshot."
            )

        for cid in common_ids:
            cli_item = cli_map[cid]
            api_item = api_map[cid]
            label = f"'{api_item['service'] or cli_item['service']}' ({cid[:12]})"

            if cli_item["state"] != api_item["state"]:
                differences.append(
                    f"States of the container {label} differs: "
                    f"CLI='{cli_item['state']}', API='{api_item['state']}'."
                )

            if cli_item["networks"] != api_item["networks"]:
                differences.append(
                    f"Networks/IP of the container {label} differs: "
                    f"CLI={cli_item['networks']}, API={api_item['networks']}."
                )

            if cli_item["published_ports"] != api_item["published_ports"]:
                differences.append(
                    f"Published ports of the container {label} differs: "
                    f"CLI={sorted(cli_item['published_ports'])}, "
                    f"API={sorted(api_item['published_ports'])}."
                )

        is_match = len(differences) == 0
        if is_match:
            summary = (
                f"The CLI and API data match completely "
                f"(containers checked: {len(common_ids)})."
            )
        else:
            summary = (
                f"Differs detected between CLI and API: {len(differences)}."
            )

        return ComparisonResult(
            is_match=is_match,
            total_cli=len(cli_map),
            total_api=len(api_map),
            matched_ids=common_ids,
            only_in_cli=only_in_cli,
            only_in_api=only_in_api,
            differences=differences,
            summary=summary,
        )