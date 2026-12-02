"""De motor: zet de rekenkern op zoals de HA-integratie dat doet, en pollt."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Callable

from . import hacompat

hacompat.install()

from .config import Config  # noqa: E402
from .core.adaptive import Adaptive  # noqa: E402
from .core.controls import Controls, Settings  # noqa: E402
from .core.coordinator import NextCoordinator  # noqa: E402
from .core.diagnostics_report import Diagnostics  # noqa: E402
from .core.tuya import TuyaCoordinator  # noqa: E402

_LOGGER = logging.getLogger(__name__)
ENTRY_ID = "web"


class Engine:
    def __init__(self, cfg: Config, data_dir: str) -> None:
        self.cfg = cfg
        self.hass = hacompat.HomeAssistant(data_dir)
        self.coordinator = None
        self._task: asyncio.Task | None = None
        self._listeners: list[Callable[[], None]] = []
        self.last_poll: float | None = None
        self.started: float = time.time()

    # ── opbouw (spiegel van _async_finish_setup in de integratie) ──
    def _make_coordinator(self):
        c = self.cfg
        ext = c.external or {}
        if c.connection == "tuya":
            return TuyaCoordinator(
                self.hass, host=c.host, device_id=c.device_id, local_key=c.local_key,
                protocol=c.protocol, scan_interval=c.scan_interval, entry_id=ENTRY_ID,
                ext_power_entity=ext.get("power"), ext_energy_entity=ext.get("energy"),
            )
        return NextCoordinator(
            self.hass, host=c.host, port=c.port, slave=c.slave,
            scan_interval=c.scan_interval, expert_mode=c.expert_mode,
            param_interval=c.param_interval, entry_id=ENTRY_ID,
            ext_power_entity=ext.get("power"), ext_energy_entity=ext.get("energy"),
        )

    async def async_setup(self) -> None:
        coordinator = self._make_coordinator()
        await coordinator.energy.async_load()
        settings = Settings(self.hass, ENTRY_ID)
        await settings.async_load()
        ext = self.cfg.external or {}
        coordinator.controls = Controls(self.hass, coordinator, settings)
        coordinator.controls.weather_entity = ext.get("weather")
        coordinator.controls.room_entity = ext.get("room")
        coordinator.controls.phase_entity = ext.get("phase_current")
        adaptive = Adaptive(self.hass, coordinator.controls, ENTRY_ID)
        await adaptive.async_load()
        adaptive.price_entity = ext.get("price")
        adaptive.solar_entity = ext.get("solar")
        coordinator.controls.adaptive = adaptive
        diagnostics = Diagnostics(self.hass, coordinator, ENTRY_ID)
        await diagnostics.async_load()
        coordinator.diagnostics = diagnostics
        coordinator.async_add_listener(self._notify)
        self.coordinator = coordinator

    # ── poll-lus ──
    async def _loop(self) -> None:
        while True:
            start = time.monotonic()
            await self.coordinator.async_refresh()
            self.last_poll = time.time()
            elapsed = time.monotonic() - start
            await asyncio.sleep(max(1.0, self.cfg.scan_interval - elapsed))

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="nexthp-poll")

    async def async_stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        c = self.coordinator
        if c is not None:
            await self.hass.async_flush_saves()
            await c.energy.async_save()
            if c.controls and c.controls.adaptive:
                await c.controls.adaptive.async_save()
            if c.diagnostics:
                await c.diagnostics.async_save()
            client = getattr(c, "_client", None)
            if client is not None:
                try:
                    client.close()
                except Exception:  # noqa: BLE001
                    pass

    # ── luisteraars (websocket) ──
    def add_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb)

    def _notify(self) -> None:
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Fout bij doorgeven update")

    # ── toestand voor de webpagina ──
    @property
    def connected(self) -> bool:
        return bool(self.coordinator and self.coordinator.last_update_success)

    def status(self) -> dict:
        c = self.coordinator
        err = c.last_exception if c else None
        return {
            "connected": self.connected,
            "transport": self.cfg.connection,
            "host": self.cfg.host,
            "last_poll": self.last_poll,
            "scan_interval": self.cfg.scan_interval,
            "error": str(err) if err else None,
            "notifications": list(self.hass.notifications.values()),
        }
