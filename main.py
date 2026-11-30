import argparse
import json
import sys
from dataclasses import replace

from collectors.base import CollectorError, DockerCollector
from collectors.cli_collector import DockerCliCollector
from collectors.api_collector import DockerApiCollector
from config import AppConfig, load_config
from models import NetworkCheckResult, HttpCheckReport, ComparisonResult
from services.network_validator import NetworkValidator
from services.http_checker import HttpChecker
from services.inventiry_comparator import InventoryComparator
from services.reporter import ReportWriter
from services.monitor import PeriodicMonitor


def run_monitoring(
    config: AppConfig,
    interval: int,
    monitoring_path: str,
    max_checks: int,
) -> None:
    
    api_collector = DockerApiCollector(config)
    http_checker = HttpChecker(
        proxy_url=config.proxy_url,
        timeout=config.http_timeout,
    )
    monitor = PeriodicMonitor(
        api_collector=api_collector,
        http_checker=http_checker,
    )
    monitor.run(
        interval_seconds=interval,
        output_path=monitoring_path,
        max_checks=max_checks,
    )


def run_full_audit(
    config: AppConfig,
    inventory_path: str,
    report_path: str,
) -> None:
    
    collectors: dict[str, DockerCollector] = {
        "cli": DockerCliCollector(config),
        "api": DockerApiCollector(config),
    }

    print("=== Inventory collection via Docker CLI and Docker Engine API ===")
    snapshots = {
        name: collector.collect()
        for name, collector in collectors.items()
    }
    cli_snapshot = snapshots["cli"]
    api_snapshot = snapshots["api"]
    print(
        f"CLI: {len(cli_snapshot.containers)} containers | "
        f"API: {len(api_snapshot.containers)} containers | "
        f"Host: {api_snapshot.host}"
    )

    network_result = NetworkValidator(
        proxy_service=config.proxy_service
    ).validate(api_snapshot)
    print_network_report(network_result)

    http_report = HttpChecker(
        proxy_url=config.proxy_url,
        timeout=config.http_timeout,
    ).run_consecutive_checks(count=2)
    print_http_report(http_report)

    comparison_result = InventoryComparator().compare(cli_snapshot, api_snapshot)
    print_comparison_report(comparison_result)

    writer = ReportWriter()
    saved_json = writer.save_inventory_json(
        cli_snapshot=cli_snapshot,
        api_snapshot=api_snapshot,
        output_path=inventory_path,
    )
    saved_csv = writer.save_report_csv(
        cli_snapshot=cli_snapshot,
        api_snapshot=api_snapshot,
        network_result=network_result,
        http_report=http_report,
        comparison_result=comparison_result,
        output_path=report_path,
    )

    print("\n=== Saving results ===")
    print(f"Inventory saved in: {saved_json.resolve()}")
    print(f"Final report saved in: {saved_csv.resolve()}")


def print_comparison_report(result: ComparisonResult) -> None:
    print("\n=== Comparison of CLI and API results ===")
    print(f"Containers int the CLI: {result.total_cli} | Containers int the API: {result.total_api}")
    print(f"Matched by full ID: {len(result.matched_ids)}")
    print(f"Summary: {result.summary}")
    for diff in result.differences:
        print(f"  - [DIFFERENCE] {diff}")


def run_comparison(config: AppConfig) -> None:
    cli_snapshot = DockerCliCollector(config).collect()
    api_snapshot = DockerApiCollector(config).collect()

    comparator = InventoryComparator()
    result = comparator.compare(cli_snapshot, api_snapshot)
    print_comparison_report(result)


def print_http_report(report: HttpCheckReport) -> None:
    print("\n=== HTTP-verification via web-proxy ===")
    for item in report.checks:
        if item.error:
            print(f"Request #{item.attempt} ({item.url}): ERROR -> {item.error}")
        else:
            print(
                f"Request #{item.attempt} ({item.url}): "
                f"HTTP {item.status_code} | time: {item.elapsed_seconds:.4f} s | "
                f"counter: {item.visits} | response: {item.body_preview}"
            )
    print(f"Summary: {report.summary}")


def run_http_check(config: AppConfig) -> None:
    checker = HttpChecker(proxy_url=config.proxy_url, timeout=config.http_timeout)
    report = checker.run_consecutive_checks(count=2)
    print_http_report(report)


def print_network_report(result: NetworkCheckResult) -> None:
    print("\n=== Table: Network -> Connected containers ===")
    if not result.network_table:
        print("(Network has not been find)")
    else:
        print(f"{'NETWORK':<25} | CONNECTED CONTAINERS")
        print("-" * 75)
        for net_name, containers in result.network_table.items():
            print(f"{net_name:<25} | {', '.join(containers)}")

    print("\n=== Published ports check ===")
    print(f"Validation result: {result.status_message}")
    for violation in result.violations:
        print(f"  - [VIOLATION] {violation}")


def run_network_check(config: AppConfig) -> None:
    snapshot = DockerApiCollector(config).collect()
    validator = NetworkValidator(proxy_service=config.proxy_service)
    result = validator.validate(snapshot)
    print_network_report(result)


def run_collection(collectors: list[DockerCollector]) -> None:
    for collector in collectors:
        print(f"\n=== Collecting via {collector.source_name.upper()} ===")
        snapshot = collector.collect()
        print(json.dumps(snapshot.to_dict(), indent=2, ensure_ascii=False))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Docker container network inventory, audit, and monitoring utility."
    )
    parser.add_argument(
        "--mode",
        choices=[
            "audit",
            "monitor",
            "cli", 
            "api", 
            "collect", 
            "network", 
            "http", 
            "compare"
        ],
        default="audit",
        help="Execution mode (default: audit — full run + save inventory.json & report.csv).",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=10,
        help="Polling interval in seconds for monitor mode (default: 10).",
    )
    parser.add_argument(
        "--monitoring-file",
        default="output/monitoring.csv",
        help="Output path for periodic monitoring CSV log (default: monitoring.csv).",
    )
    parser.add_argument(
        "--max-checks",
        type=int,
        default=0,
        help="Optional limit of monitoring iterations (0 = run until Ctrl+C).",
    )
    parser.add_argument(
        "--inventory-file",
        default="output/inventory.json",
        help="Output path for JSON inventory file (default: inventory.json).",
    )
    parser.add_argument(
        "--report-file",
        default="output/report.csv",
        help="Output path for CSV summary report (default: report.csv).",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()

    try:
        if args.mode == "audit":
            run_full_audit(config, args.inventory_file, args.report_file)
        elif args.mode == "monitor":
            run_monitoring(
                config=config,
                interval=args.interval,
                monitoring_path=args.monitoring_file,
                max_checks=args.max_checks
            )
        elif args.mode == "cli":
            run_collection([DockerCliCollector(config)])
        elif args.mode == "api":
            run_collection([DockerApiCollector(config)])
        elif args.mode == "collect":
            collectors: list[DockerCollector] = [
                DockerCliCollector(config),
                DockerApiCollector(config),
            ]
            run_collection(collectors)
        elif args.mode == "network":
            run_network_check(config)
        elif args.mode == "http":
            run_http_check(config)
        elif args.mode == "compare":
            run_comparison(config)
    except CollectorError as err:
        print(f"[ERROR] {err}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())