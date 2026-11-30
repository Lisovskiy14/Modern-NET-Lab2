import csv
import json
from pathlib import Path
from typing import Any

from models import (
    ComparisonResult,
    HttpCheckReport,
    InventorySnapshot,
    NetworkCheckResult,
    utc_now_iso,
)


class ReportWriter:

    def save_inventory_json(
        self,
        cli_snapshot: InventorySnapshot,
        api_snapshot: InventorySnapshot,
        output_path: str | Path = "inventory.json",
    ) -> Path:
        
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)

        payload: dict[str, Any] = {
            "generated_at": utc_now_iso(),
            "host": api_snapshot.host or cli_snapshot.host,
            "compose_project": api_snapshot.compose_project,
            "inventories": {
                "cli": cli_snapshot.to_dict(),
                "api": api_snapshot.to_dict(),
            },
        }

        with target.open("w", encoding="utf-8") as file:
            json.dump(payload, file, indent=2, ensure_ascii=False)

        return target

    def save_report_csv(
        self,
        cli_snapshot: InventorySnapshot,
        api_snapshot: InventorySnapshot,
        network_result: NetworkCheckResult,
        http_report: HttpCheckReport,
        comparison_result: ComparisonResult,
        output_path: str | Path = "report.csv",
    ) -> Path:

        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)

        timestamp = utc_now_iso()
        rows: list[dict[str, str]] = [
            {
                "timestamp": timestamp,
                "category": "Inventory",
                "check_name": "Docker CLI collection (Paramiko)",
                "status": "OK",
                "details": (
                    f"Host: {cli_snapshot.host}; project: {cli_snapshot.compose_project}; "
                    f"containers: {len(cli_snapshot.containers)}"
                ),
            },
            {
                "timestamp": timestamp,
                "category": "Inventory",
                "check_name": "Docker Engine API collection (SDK)",
                "status": "OK",
                "details": (
                    f"Host: {api_snapshot.host}; project: {api_snapshot.compose_project}; "
                    f"containers: {len(api_snapshot.containers)}"
                ),
            },
            {
                "timestamp": timestamp,
                "category": "Network",
                "check_name": "Network -> Containers mapping",
                "status": "OK" if network_result.network_table else "WARN",
                "details": "; ".join(
                    f"{net}: {', '.join(members)}"
                    for net, members in network_result.network_table.items()
                )
                or "No networks found",
            },
            {
                "timestamp": timestamp,
                "category": "Network",
                "check_name": "Host port publishing policy",
                "status": "PASS" if network_result.is_compliant else "FAIL",
                "details": (
                    network_result.status_message
                    if network_result.is_compliant
                    else f"{network_result.status_message}: "
                    + " | ".join(network_result.violations)
                ),
            },
        ]

        for item in http_report.checks:
            if item.error:
                status = "FAIL"
                details = f"URL: {item.url}; error: {item.error}"
            else:
                status = "PASS" if item.status_code == 200 else "FAIL"
                details = (
                    f"URL: {item.url}; HTTP {item.status_code}; "
                    f"time: {item.elapsed_seconds:.4f}s; visits: {item.visits}"
                )

            rows.append(
                {
                    "timestamp": timestamp,
                    "category": "HTTP",
                    "check_name": f"Proxy GET request #{item.attempt}",
                    "status": status,
                    "details": details,
                }
            )

        rows.append(
            {
                "timestamp": timestamp,
                "category": "HTTP",
                "check_name": "Chain proxy -> app -> db",
                "status": "PASS" if http_report.chain_confirmed else "FAIL",
                "details": http_report.summary,
            }
        )

        comparison_details = comparison_result.summary
        if comparison_result.differences:
            comparison_details += " | " + " ; ".join(comparison_result.differences)

        rows.append(
            {
                "timestamp": timestamp,
                "category": "Comparison",
                "check_name": "CLI vs API consistency",
                "status": "PASS" if comparison_result.is_match else "FAIL",
                "details": comparison_details,
            }
        )

        fieldnames = ["timestamp", "category", "check_name", "status", "details"]

        with target.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        return target