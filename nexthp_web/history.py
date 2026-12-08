"""Geschiedenis: één regel per minuut in SQLite, plus een dagoverzicht.

Schrijft in blokken (standaard elke 10 minuten) om de SD-kaart te sparen.
Minuutgegevens blijven 35 dagen; het dagoverzicht blijft altijd.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta

from .hacompat import dt_util

_LOGGER = logging.getLogger(__name__)

DB_FILE = "history.db"
SAMPLE_SECONDS = 60
FLUSH_SECONDS = 600
KEEP_DAYS = 35

# kolom → sleutel in de pompgegevens (of een functie van de gegevens)
COLUMNS: dict[str, object] = {
    "outdoor": "Ambient Temp. T1",
    "supply": "Water Outlet Temp. T7",
    "ret": "Water Inlet Temp. T6",
    "setpoint": "Temp. Set Heating",
    "hz": "Compressor Running Frequency",
    "fan": "Fan Running Speed",
    "power_kw": "Electrical Power Used",
    "heat_kw": lambda d: _heat_kw(d),
    "cop": "COP",
    "flow": "Water Flow",
    "season_heat": "Season Heat",
    "season_elec": "Season Electrical Energy",
    "running": lambda d: 1 if (d.get("Compressor Running Frequency") or 0) > 0 else 0,
    "defrost": lambda d: 1 if d.get("Running Status: System Frosting") else 0,
}
EXTRA = ("room", "phase")


def _heat_kw(d: dict) -> float | None:
    """Geleverde warmte [kW] uit debiet en temperatuurverschil (0 als de compressor stilstaat)."""
    from .core.energy import EnergyTracker  # noqa: PLC0415

    if (d.get("Compressor Running Frequency") or 0) <= 0:
        return 0.0
    kw = EnergyTracker.thermal_kw(d)
    return round(kw, 3) if kw is not None else None   # externe waarden (MQTT), door de motor aangeleverd

RANGES = {  # bereik → (seconden terug, emmergrootte in seconden)
    "6h": (6 * 3600, 60),
    "24h": (24 * 3600, 300),
    "7d": (7 * 86400, 1800),
    "30d": (30 * 86400, 7200),
}
SERIES = ("outdoor", "supply", "ret", "setpoint", "hz", "power_kw", "heat_kw", "cop", "room", "phase")


class History:
    def __init__(self, data_dir: str) -> None:
        self.path = os.path.join(data_dir, DB_FILE)
        self._buffer: list[tuple] = []
        self._last_sample = 0.0
        self._last_flush = time.time()
        self._lock = threading.Lock()
        os.makedirs(data_dir, exist_ok=True)
        with self._connect() as db:
            cols = ", ".join(f"{c} REAL" for c in (*COLUMNS, *EXTRA))
            db.execute(f"CREATE TABLE IF NOT EXISTS samples (ts INTEGER PRIMARY KEY, {cols})")
            db.execute(
                "CREATE TABLE IF NOT EXISTS daily (day TEXT PRIMARY KEY, heat_kwh REAL, elec_kwh REAL,"
                " cop REAL, outdoor REAL, run_h REAL, defrost_min REAL)"
            )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        return db

    # ── vastleggen ──
    def sample(self, data: dict, extra: dict | None = None, now: float | None = None) -> None:
        """Eén regel per minuut in het geheugen; schrijft niet zelf."""
        now = now or time.time()
        if now - self._last_sample < SAMPLE_SECONDS - 1:
            return
        self._last_sample = now
        row = [int(now)]
        for spec in COLUMNS.values():
            value = spec(data) if callable(spec) else data.get(spec)
            row.append(value if isinstance(value, (int, float)) and not isinstance(value, bool) else
                       (int(value) if isinstance(value, bool) else None))
        for key in EXTRA:
            value = (extra or {}).get(key)
            row.append(float(value) if isinstance(value, (int, float)) else None)
        self._buffer.append(tuple(row))

    def due(self, now: float | None = None) -> bool:
        return bool(self._buffer) and (now or time.time()) - self._last_flush >= FLUSH_SECONDS

    def flush(self) -> None:
        """Schrijf de buffer weg (in een werkthread aanroepen)."""
        with self._lock:
            rows, self._buffer = self._buffer, []
            self._last_flush = time.time()
            if not rows:
                return
            marks = ", ".join("?" * (1 + len(COLUMNS) + len(EXTRA)))
            with self._connect() as db:
                db.executemany(f"INSERT OR REPLACE INTO samples VALUES ({marks})", rows)
                self._close_days(db)
                db.execute("DELETE FROM samples WHERE ts < ?", (int(time.time()) - KEEP_DAYS * 86400,))

    # ── dagoverzicht ──
    @staticmethod
    def _day_bounds(day: str) -> tuple[int, int]:
        start = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=dt_util.get_default_time_zone())
        return int(start.timestamp()), int((start + timedelta(days=1)).timestamp())

    def _summarise(self, db: sqlite3.Connection, day: str) -> dict | None:
        lo, hi = self._day_bounds(day)
        rows = db.execute(
            "SELECT ts, season_heat, season_elec, outdoor, running, defrost FROM samples"
            " WHERE ts >= ? AND ts < ? ORDER BY ts", (lo, hi)).fetchall()
        if not rows:
            return None
        heat = elec = 0.0
        prev_h = prev_e = None
        for _ts, h, e, *_ in rows:
            if h is not None and prev_h is not None and h >= prev_h:
                heat += h - prev_h
            if e is not None and prev_e is not None and e >= prev_e:
                elec += e - prev_e
            prev_h = h if h is not None else prev_h
            prev_e = e if e is not None else prev_e
        outdoor = [r[3] for r in rows if r[3] is not None]
        return {
            "day": day,
            "heat_kwh": round(heat, 2),
            "elec_kwh": round(elec, 2),
            "cop": round(heat / elec, 2) if elec > 0.05 else None,
            "outdoor": round(sum(outdoor) / len(outdoor), 1) if outdoor else None,
            "run_h": round(sum(1 for r in rows if r[4]) * SAMPLE_SECONDS / 3600, 1),
            "defrost_min": round(sum(1 for r in rows if r[5]) * SAMPLE_SECONDS / 60, 0),
        }

    def _close_days(self, db: sqlite3.Connection) -> None:
        """Leg afgelopen dagen vast in 'daily' (blijft na het opruimen bewaard)."""
        today = dt_util.now().strftime("%Y-%m-%d")
        first = db.execute("SELECT MIN(ts) FROM samples").fetchone()[0]
        if first is None:
            return
        day = dt_util.as_local(dt_util.utc_from_timestamp(first)).date()
        known = {r[0] for r in db.execute("SELECT day FROM daily")}
        while day.isoformat() < today:
            name = day.isoformat()
            if name not in known:
                row = self._summarise(db, name)
                if row:
                    db.execute("INSERT OR REPLACE INTO daily VALUES (:day, :heat_kwh, :elec_kwh, :cop,"
                               " :outdoor, :run_h, :defrost_min)", row)
            day += timedelta(days=1)

    # ── opvragen ──
    def series(self, range_name: str) -> dict:
        span, bucket = RANGES.get(range_name, RANGES["24h"])
        self._flush_into_view()
        since = int(time.time()) - span
        cols = ", ".join(f"AVG({c})" for c in SERIES)
        with self._connect() as db:
            rows = db.execute(
                f"SELECT (ts / {bucket}) * {bucket} AS t, {cols} FROM samples WHERE ts >= ?"
                " GROUP BY t ORDER BY t", (since,)).fetchall()
        out = {"t": [r[0] for r in rows]}
        for i, name in enumerate(SERIES, start=1):
            out[name] = [None if r[i] is None else round(r[i], 2) for r in rows]
        return out

    def daily(self, days: int = 60) -> list[dict]:
        self._flush_into_view()
        today = dt_util.now().date()
        names = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
        with self._connect() as db:
            stored = {r[0]: r for r in db.execute(
                "SELECT day, heat_kwh, elec_kwh, cop, outdoor, run_h, defrost_min FROM daily WHERE day >= ?",
                (names[0],))}
            result = []
            for name in names:
                if name in stored:
                    r = stored[name]
                    result.append(dict(zip(("day", "heat_kwh", "elec_kwh", "cop", "outdoor", "run_h",
                                            "defrost_min"), r)))
                else:
                    row = self._summarise(db, name)
                    if row:
                        result.append(row)
        return result

    def _flush_into_view(self) -> None:
        """Voor een grafiek: wat nog in de buffer zit telt mee."""
        if self._buffer:
            self.flush()
