"""Per-call caps and a daily usage counter.

Bloomberg limits how much data a Desktop API user can pull in a day and a
month. The exact limits are not published, so this module uses a
conservative proxy: one "data point" is one value returned (one
security x field for bdp, one security x field x date for bdh, one row
for bds, bars and ticks). Every limit can be changed with an environment
variable, set in the MCP client's config for this server.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from datetime import date
from pathlib import Path


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a whole number, got {raw!r}") from exc


@dataclass(frozen=True)
class Limits:
    max_tickers: int = 50
    max_fields: int = 25
    max_rows: int = 5_000
    max_bdh_days: int = 3_660  # about 10 years of calendar days
    max_bar_days: int = 10
    max_tick_minutes: int = 120
    daily_points: int = 50_000

    @classmethod
    def from_env(cls) -> "Limits":
        d = cls()
        return cls(
            max_tickers=_env_int("BLP_MCP_MAX_TICKERS", d.max_tickers),
            max_fields=_env_int("BLP_MCP_MAX_FIELDS", d.max_fields),
            max_rows=_env_int("BLP_MCP_MAX_ROWS", d.max_rows),
            max_bdh_days=_env_int("BLP_MCP_MAX_BDH_DAYS", d.max_bdh_days),
            max_bar_days=_env_int("BLP_MCP_MAX_BAR_DAYS", d.max_bar_days),
            max_tick_minutes=_env_int("BLP_MCP_MAX_TICK_MINUTES", d.max_tick_minutes),
            daily_points=_env_int("BLP_MCP_DAILY_POINTS", d.daily_points),
        )


class LimitExceeded(Exception):
    """A request would break a per-call cap or the daily budget."""


def default_usage_path() -> Path:
    override = os.environ.get("BLP_MCP_USAGE_FILE")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "state")
    return Path(base) / "blpapi-mcp" / "usage.json"


class UsageCounter:
    """Daily totals kept in a small JSON file so they survive restarts.

    The day rolls over at local midnight. Claude Desktop and Claude Code
    each start their own copy of the server; both read and write the same
    file, so the total covers both.
    """

    def __init__(self, path: Path, daily_points: int):
        self.path = path
        self.daily_points = daily_points
        self._lock = threading.Lock()

    def _load(self) -> dict:
        today = date.today().isoformat()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            data = {}
        if data.get("date") != today:
            data = {"date": today, "data_points": 0, "requests": 0, "securities": []}
        return data

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def check(self, estimated_points: int) -> None:
        """Refuse a request whose estimate would take today's total over budget."""
        with self._lock:
            data = self._load()
        used = data["data_points"]
        if used + estimated_points > self.daily_points:
            raise LimitExceeded(
                f"Daily budget: {used:,} of {self.daily_points:,} data points used today; "
                f"this request is estimated at {estimated_points:,}. Narrow the request "
                f"(fewer tickers, fields or dates) or raise BLP_MCP_DAILY_POINTS."
            )

    def record(self, points: int, securities: list[str]) -> dict:
        with self._lock:
            data = self._load()
            data["data_points"] += int(points)
            data["requests"] += 1
            seen = set(data["securities"])
            data["securities"] = sorted(seen | {s for s in securities if s})
            self._save(data)
        return self.summary(data)

    def summary(self, data: dict | None = None) -> dict:
        if data is None:
            with self._lock:
                data = self._load()
        return {
            "date": data["date"],
            "data_points_today": data["data_points"],
            "daily_budget": self.daily_points,
            "requests_today": data["requests"],
            "unique_securities_today": len(data["securities"]),
        }


def check_count(label: str, n: int, cap: int, env: str) -> None:
    if n > cap:
        raise LimitExceeded(
            f"{n} {label} requested; the per-call cap is {cap}. Split the request "
            f"into smaller calls or raise {env}."
        )
