import csv
import time
from pathlib import Path

from collectors.api_collector import DockerApiCollector
from collectors.base import CollectorError
from models import ServiceStatesSnapshot, utc_now_iso
from services.http_checker import HttpChecker


class PeriodicMonitor:

    def __init__(
        self,
        api_collector: DockerApiCollector,
        http_checker: HttpChecker,
    ) -> None:
        self.api_collector = api_collector
        self.http_checker = http_checker

    def _poll_safely(
        self,
        service_names: list[str],
    ) -> ServiceStatesSnapshot:
        try:
            return self.api_collector.poll_states()
        except CollectorError as exc:
            print(f"[{utc_now_iso()}] [WARN] Docker API polling error: {exc}")
            return ServiceStatesSnapshot(
                timestamp=utc_now_iso(),
                states={svc: "DOCKER_ERROR" for svc in service_names},
            )

    def run(
        self,
        interval_seconds: int = 10,
        output_path: str | Path = "monitoring.csv",
        max_checks: int = 0,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("Monitoring interval must be a positive integer.")

        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)

        try:
            with self.api_collector:
                initial_snapshot = self.api_collector.poll_states()
                service_names = sorted(initial_snapshot.states.keys())

                if not service_names:
                    print("[WARN] Compose-project containers not found.")
                    return

                fieldnames = ["timestamp", *service_names, "http_status"]

                print(
                    f"=== Initiating periodic monitoring "
                    f"(interval: {interval_seconds} s, File: {target.resolve()}) ==="
                )
                print("To finish press Ctrl+C.\n")

                with target.open("w", encoding="utf-8", newline="") as csv_file:
                    writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
                    writer.writeheader()
                    csv_file.flush()

                    iteration = 0
                    while True:
                        iteration += 1
                        started = time.monotonic()

                        snapshot = (
                            initial_snapshot
                            if iteration == 1
                            else self._poll_safely(service_names)
                        )

                        http_item = self.http_checker.check_once(attempt=iteration)
                        http_status = (
                            str(http_item.status_code)
                            if http_item.status_code is not None
                            else f"ERROR: {http_item.error}"
                        )

                        row: dict[str, str] = {"timestamp": snapshot.timestamp}
                        for svc in service_names:
                            row[svc] = snapshot.states.get(svc, "missing")
                        row["http_status"] = http_status

                        writer.writerow(row)
                        csv_file.flush()

                        states_str = ", ".join(f"{svc}={row[svc]}" for svc in service_names)
                        print(
                            f"[{snapshot.timestamp}] #{iteration:02d} | "
                            f"{states_str} | HTTP: {http_status}"
                        )

                        if max_checks > 0 and iteration >= max_checks:
                            break

                        elapsed = time.monotonic() - started
                        time.sleep(max(0.0, interval_seconds - elapsed))
        except KeyboardInterrupt:
            print(
                f"\nMonitoring has stopped by user. "
                f"Saved results in: {target.resolve()}"
            )