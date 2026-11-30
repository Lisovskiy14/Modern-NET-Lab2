import re

import requests

from models import HttpCheckItem, HttpCheckReport


class HttpChecker:

    _VISITS_PATTERN = re.compile(r"visited this page (\d+) times", re.IGNORECASE)

    def __init__(self, proxy_url: str, timeout: int = 5) -> None:
        self.proxy_url = proxy_url
        self.timeout = timeout

    def _extract_visits(self, body: str) -> int | None:
        match = self._VISITS_PATTERN.search(body)
        return int(match.group(1)) if match else None

    def check_once(self, attempt: int = 1) -> HttpCheckItem:
        try:
            response = requests.get(self.proxy_url, timeout=self.timeout)
            body = response.text.strip()
            return HttpCheckItem(
                attempt=attempt,
                url=self.proxy_url,
                status_code=response.status_code,
                elapsed_seconds=round(response.elapsed.total_seconds(), 4),
                body_preview=body[:200],
                visits=self._extract_visits(body),
                error=None,
            )
        except requests.RequestException as exc:
            return HttpCheckItem(
                attempt=attempt,
                url=self.proxy_url,
                status_code=None,
                elapsed_seconds=None,
                body_preview="",
                visits=None,
                error=f"{type(exc).__name__}: {exc}",
            )

    def run_consecutive_checks(self, count: int = 2) -> HttpCheckReport:
        checks = [self.check_once(attempt=i) for i in range(1, count + 1)]

        all_ok = all(item.status_code == 200 for item in checks)
        visits_values = [item.visits for item in checks if item.visits is not None]

        chain_confirmed = False
        if not all_ok:
            statuses = [
                str(item.status_code) if item.status_code is not None else f"ERROR ({item.error})"
                for item in checks
            ]
            summary = (
                f"Verification failed: HTTP 200 was expected, "
                f"received {', '.join(statuses)}."
            )
        elif (
            len(visits_values) == len(checks)
            and len(visits_values) >= 2
            and visits_values[-1] > visits_values[0]
        ):
            chain_confirmed = True
            summary = (
                f"Interaction 'proxy -> app -> db' confirmed: "
                f"all requests returned HTTP 200, counter was incremented "
                f"from {visits_values[0]} to {visits_values[-1]}."
            )
        else:
            summary = (
                "HTTP 200 was received, but failed to confirm the increment "
                "in the visit counter in the response body."
            )

        return HttpCheckReport(
            checks=checks,
            chain_confirmed=chain_confirmed,
            summary=summary,
        )