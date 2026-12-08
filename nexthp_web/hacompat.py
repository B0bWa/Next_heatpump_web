"""Klein stukje "Home Assistant" zodat de rekenkern zonder HA draait.

De regel- en rekencode (uitlezen, COP, stooklijn, PI-regeling, gebouwmodel,
fasebewaking, rapport) komt ongewijzigd uit de HA-integratie
next_heatpump_homey (zie nexthp_web/core). Die code gebruikt maar een paar
onderdelen van Home Assistant. Dit bestand levert precies die onderdelen,
met hetzelfde gedrag, zodat beide projecten dezelfde code delen.

`install()` moet aangeroepen zijn vóór de eerste import uit nexthp_web.core.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import types
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any, Callable
from zoneinfo import ZoneInfo

_LOGGER = logging.getLogger(__name__)

STATE_UNAVAILABLE = "unavailable"
STATE_UNKNOWN = "unknown"


# ── homeassistant.util.dt ────────────────────────────────────────────────
class _DtUtil:
    def __init__(self) -> None:
        self._tz: tzinfo = ZoneInfo(os.environ.get("TZ", "Europe/Amsterdam"))

    def set_default_time_zone(self, tz: tzinfo) -> None:
        self._tz = tz

    def get_default_time_zone(self) -> tzinfo:
        return self._tz

    def now(self, time_zone: tzinfo | None = None) -> datetime:
        return datetime.now(time_zone or self._tz)

    def utcnow(self) -> datetime:
        return datetime.now(timezone.utc)

    def as_local(self, dt: datetime) -> datetime:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(self._tz)

    def utc_from_timestamp(self, ts: float) -> datetime:
        return datetime.fromtimestamp(ts, timezone.utc)

    def parse_datetime(self, value: str) -> datetime | None:
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None


dt_util = _DtUtil()


# ── States (wat in HA hass.states is) ───────────────────────────────────
@dataclass
class State:
    entity_id: str
    state: str
    attributes: dict = field(default_factory=dict)
    last_updated: datetime = field(default_factory=lambda: dt_util.utcnow())

    @property
    def last_changed(self) -> datetime:
        return self.last_updated


class StateMachine:
    """Externe waarden (MQTT, weer) onder een entiteitsnaam, zoals in HA."""

    def __init__(self) -> None:
        self._states: dict[str, State] = {}

    def get(self, entity_id: str | None) -> State | None:
        return self._states.get(entity_id) if entity_id else None

    def async_set(self, entity_id: str, state: Any, attributes: dict | None = None) -> None:
        self._states[entity_id] = State(entity_id, str(state), dict(attributes or {}))

    def async_remove(self, entity_id: str) -> None:
        self._states.pop(entity_id, None)

    def all(self) -> list[State]:
        return list(self._states.values())


class _Config:
    def __init__(self, config_dir: str) -> None:
        self.config_dir = config_dir
        self.latitude: float | None = None     # door de webapp gezet (Instellingen → Weer)
        self.longitude: float | None = None

    def path(self, *parts: str) -> str:
        return os.path.join(self.config_dir, *parts)


class HomeAssistant:
    """Het minimale 'hass'-object dat de kern gebruikt."""

    def __init__(self, config_dir: str) -> None:
        self.config = _Config(config_dir)
        self.states = StateMachine()
        self.data: dict = {}
        self.notifications: dict[str, dict] = {}
        self.loop = asyncio.get_event_loop()
        self._pending_saves: set = set()
        self._tasks: set = set()
        self._session = None

    async def async_add_executor_job(self, func: Callable, *args):
        return await asyncio.get_running_loop().run_in_executor(None, func, *args)

    def async_create_task(self, coro, *_a, **_kw) -> asyncio.Task:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def async_close(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        if self._session is not None and not self._session.closed:
            await self._session.close()

    async def async_flush_saves(self) -> None:
        for store in list(self._pending_saves):
            await store.async_flush()


# ── homeassistant.helpers.storage.Store ─────────────────────────────────
class Store:
    """JSON-opslag in <data>/.storage/<key>, net als in HA."""

    def __init__(self, hass: HomeAssistant, version: int, key: str, **_kw) -> None:
        self.hass = hass
        self.version = version
        self.key = key
        self.path = hass.config.path(".storage", key)
        self._delayed: Callable[[], Any] | None = None
        self._timer: asyncio.TimerHandle | None = None

    async def async_load(self):
        def _read():
            try:
                with open(self.path, encoding="utf-8") as fh:
                    return json.load(fh).get("data")
            except FileNotFoundError:
                return None
            except (OSError, ValueError):
                _LOGGER.exception("Opslag %s onleesbaar, begin opnieuw", self.key)
                return None

        return await self.hass.async_add_executor_job(_read)

    def _write(self, data) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"version": self.version, "key": self.key, "data": data}, fh, default=str)
        os.replace(tmp, self.path)

    async def async_save(self, data) -> None:
        self._cancel()
        await self.hass.async_add_executor_job(self._write, data)

    def async_delay_save(self, data_func, delay: float = 0) -> None:
        """Bundelt schrijfacties: spaart de SD-kaart."""
        self._delayed = data_func if callable(data_func) else (lambda d=data_func: d)
        self.hass._pending_saves.add(self)
        if self._timer is None:
            loop = asyncio.get_running_loop()
            self._timer = loop.call_later(
                delay, lambda: asyncio.ensure_future(self.async_flush())
            )

    def _cancel(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._delayed = None
        self.hass._pending_saves.discard(self)

    async def async_flush(self) -> None:
        func = self._delayed
        self._cancel()
        if func is not None:
            await self.hass.async_add_executor_job(self._write, func())


# ── homeassistant.helpers.update_coordinator ────────────────────────────
class UpdateFailed(Exception):
    pass


class DataUpdateCoordinator:
    def __init__(self, hass, logger, *, name: str, update_interval: timedelta | None = None, **_kw):
        self.hass = hass
        self.logger = logger
        self.name = name
        self.update_interval = update_interval
        self.data = None
        self.last_update_success = False
        self.last_exception: Exception | None = None
        self._listeners: list[Callable[[], None]] = []
        self._refresh_lock = asyncio.Lock()

    def async_add_listener(self, update_callback: Callable[[], None], *_a) -> Callable[[], None]:
        self._listeners.append(update_callback)
        return lambda: self._listeners.remove(update_callback)

    def async_update_listeners(self) -> None:
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:  # een luisteraar mag de lus niet breken
                _LOGGER.exception("Fout in luisteraar")

    async def _async_update_data(self):  # pragma: no cover - overschreven
        raise NotImplementedError

    async def async_refresh(self) -> None:
        async with self._refresh_lock:
            try:
                self.data = await self._async_update_data()
                self.last_update_success = True
                self.last_exception = None
            except UpdateFailed as err:
                if self.last_update_success:
                    self.logger.warning("%s", err)
                self.last_update_success = False
                self.last_exception = err
            except Exception as err:  # noqa: BLE001
                self.logger.exception("Onverwachte fout bij uitlezen")
                self.last_update_success = False
                self.last_exception = err
        self.async_update_listeners()

    async def async_request_refresh(self) -> None:
        await self.async_refresh()

    async def async_config_entry_first_refresh(self) -> None:
        await self.async_refresh()

    def async_set_updated_data(self, data) -> None:
        self.data = data
        self.last_update_success = True
        self.async_update_listeners()


# ── homeassistant.components.persistent_notification ────────────────────
def _notify_create(hass: HomeAssistant, message: str, title: str | None = None,
                   notification_id: str | None = None) -> None:
    nid = notification_id or f"n{len(hass.notifications) + 1}"
    hass.notifications[nid] = {
        "id": nid, "title": title, "message": message,
        "created": dt_util.now().isoformat(timespec="seconds"),
    }


def _notify_dismiss(hass: HomeAssistant, notification_id: str) -> None:
    hass.notifications.pop(notification_id, None)


# ── homeassistant.helpers.aiohttp_client ────────────────────────────────
def _get_session(hass: HomeAssistant):
    import aiohttp  # noqa: PLC0415

    if hass._session is None or hass._session.closed:
        hass._session = aiohttp.ClientSession()
    return hass._session


# ── installatie in sys.modules ──────────────────────────────────────────
def install() -> None:
    """Registreer de nep-modules onder de namen 'homeassistant.*'."""
    if "homeassistant" in sys.modules and getattr(sys.modules["homeassistant"], "_nexthp", False):
        return

    def mod(name: str, **attrs) -> types.ModuleType:
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        sys.modules[name] = m
        return m

    root = mod("homeassistant", _nexthp=True)
    root.const = mod("homeassistant.const", STATE_UNAVAILABLE=STATE_UNAVAILABLE,
                     STATE_UNKNOWN=STATE_UNKNOWN)
    root.core = mod("homeassistant.core", HomeAssistant=HomeAssistant, State=State)
    helpers = mod("homeassistant.helpers")
    root.helpers = helpers
    helpers.storage = mod("homeassistant.helpers.storage", Store=Store)
    helpers.update_coordinator = mod(
        "homeassistant.helpers.update_coordinator",
        DataUpdateCoordinator=DataUpdateCoordinator, UpdateFailed=UpdateFailed,
    )
    helpers.device_registry = mod("homeassistant.helpers.device_registry", DeviceInfo=dict)
    helpers.aiohttp_client = mod("homeassistant.helpers.aiohttp_client", async_get_clientsession=_get_session)
    util = mod("homeassistant.util")
    root.util = util
    util.dt = dt_util
    sys.modules["homeassistant.util.dt"] = dt_util  # type: ignore[assignment]
    components = mod("homeassistant.components")
    root.components = components
    components.persistent_notification = mod(
        "homeassistant.components.persistent_notification",
        async_create=_notify_create, async_dismiss=_notify_dismiss,
    )
