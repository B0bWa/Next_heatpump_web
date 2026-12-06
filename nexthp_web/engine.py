"""De motor: zet de rekenkern op zoals de HA-integratie dat doet, en pollt."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Callable

from . import hacompat

hacompat.install()

from .config import Config  # noqa: E402
from . import controls_api  # noqa: E402
from .controls_api import ControlError  # noqa: E402
from .core.adaptive import Adaptive  # noqa: E402
from .core.controls import REG_SILENT_COMP_FREQ, Controls, Settings  # noqa: E402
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

    # ── bediening ──
    async def async_write_pump(self, key: str, value) -> None:
        c = self.coordinator
        if c is None or not c.last_update_success:
            raise ControlError("Geen verbinding met de pomp")
        reg, raw = controls_api.pump_register_value(key, value)
        if not c.can_write(reg):
            raise ControlError("Dit kan niet via deze verbinding")
        options = controls_api.options_for(c, key)
        if options is not None and value not in options:
            raise ControlError("Deze keuze kan niet via deze verbinding")
        if key == "set_heating" and c.controls.settings.get("curve_enabled"):
            raise ControlError("De stooklijn van de webapp regelt het setpoint; zet die eerst uit")
        if key == "pump_curve" and c.controls.settings.get("curve_enabled"):
            raise ControlError("De stooklijn van de webapp staat aan; de pompstooklijn blijft dan uit")
        ok = await self.hass.async_add_executor_job(c.write_register, reg, raw)
        if not ok:
            raise ControlError("De pomp nam de wijziging niet aan")
        _LOGGER.info("Webpagina: %s → %s", key, value)
        await c.async_request_refresh()

    async def async_set_settings(self, changes: dict) -> None:
        c = self.coordinator
        settings = c.controls.settings
        clean = {k: controls_api.setting_value(k, v) for k, v in changes.items()}
        merged = {k: clean.get(k, settings.get(k)) for k in ("curve_min", "curve_max")}
        if merged["curve_min"] > merged["curve_max"]:
            raise ControlError("De minimale aanvoer moet lager zijn dan de maximale")
        for key, value in clean.items():
            settings.set(key, value)
        if getattr(c.controls, "adaptive", None) is not None:
            c.controls.adaptive._last_cycle = 0
        _LOGGER.info("Webpagina: instellingen %s", clean)
        if c.last_update_success:
            await c.async_request_refresh()
        else:
            self._notify()

    def controls_state(self) -> dict:
        c = self.coordinator
        if c is None or c.controls is None:
            return {}
        s = c.controls.settings
        pump = {}
        dhw = (c.data or {}).get("DHW Tank Temp.")
        no_dhw = c.data is not None and (dhw is None or dhw <= -40)   # geen tapwatervoeler
        for key, spec in controls_api.PUMP_CONTROLS.items():
            if not c.can_write(spec["reg"]):
                continue
            if key == "set_hot_water" and no_dhw:
                continue
            item = {k: v for k, v in spec.items() if k not in ("reg", "options")}
            options = controls_api.options_for(c, key)
            if options is not None:
                item["options"] = options
            pump[key] = item
        return {
            "pump": pump,
            "settings": {k: s.get(k) for k in controls_api.SETTINGS_SPEC},
            "settings_spec": controls_api.SETTINGS_SPEC,
            "curve": dict(c.controls.curve_info or {}),
            "night_active": bool(s.get("night_active")),
            "night_limits": c.can_write(REG_SILENT_COMP_FREQ),
            "write_allowed": self.write_allowed,
        }

    write_allowed: bool = True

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
