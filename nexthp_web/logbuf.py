"""Logboek in het geheugen, voor het tabblad Diagnose.

Houdt de laatste meldingen bij (standaard 500). Dezelfde melding vlak na elkaar wordt samengevoegd
met een teller, zoals het logboek van Home Assistant ("verschijnt 7 keer").
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque

LEVELS = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}


def _short(name: str) -> str:
    for prefix in ("nexthp_web.core.", "nexthp_web.", "custom_components.next_heatpump_homey."):
        if name.startswith(prefix):
            return name[len(prefix):]
    return name


class LogBuffer(logging.Handler):
    def __init__(self, size: int = 500) -> None:
        super().__init__(logging.INFO)
        self._items: deque = deque(maxlen=size)
        self._seq = 0
        self._lock = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
            if record.exc_info:
                msg += "\n" + logging.Formatter().formatException(record.exc_info)
        except Exception:  # noqa: BLE001
            msg = str(record.msg)
        now = time.time()
        with self._lock:
            last = self._items[-1] if self._items else None
            if last and last["msg"] == msg and last["level"] == record.levelname and last["name"] == _short(record.name):
                last["count"] += 1
                last["time"] = now
                self._seq += 1
                last["seq"] = self._seq
                return
            self._seq += 1
            self._items.append({"seq": self._seq, "time": now, "first": now, "count": 1,
                                "level": record.levelname, "name": _short(record.name), "msg": msg})

    def entries(self, min_level: str = "INFO", limit: int = 500) -> list[dict]:
        lvl = LEVELS.get(str(min_level).upper(), 20)
        with self._lock:
            items = [dict(i) for i in self._items if LEVELS.get(i["level"], 20) >= lvl]
        return items[-limit:]

    def counts(self) -> dict:
        with self._lock:
            out = {"WARNING": 0, "ERROR": 0}
            for i in self._items:
                if i["level"] in ("ERROR", "CRITICAL"):
                    out["ERROR"] += i["count"]
                elif i["level"] == "WARNING":
                    out["WARNING"] += i["count"]
            return out

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def as_text(self) -> str:
        lines = []
        for i in self.entries("DEBUG"):
            t = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(i["time"]))
            rep = f" (x{i['count']}, eerst {time.strftime('%H:%M:%S', time.localtime(i['first']))})" if i["count"] > 1 else ""
            lines.append(f"{t} {i['level']} {i['name']}: {i['msg']}{rep}")
        return "\n".join(lines) + "\n"


_BUFFER: LogBuffer | None = None


def install(size: int = 500) -> LogBuffer:
    """Eén buffer aan de root-logger hangen (ook als create_app vaker wordt aangeroepen)."""
    global _BUFFER  # noqa: PLW0603
    if _BUFFER is None:
        _BUFFER = LogBuffer(size)
        logging.getLogger().addHandler(_BUFFER)
    return _BUFFER
