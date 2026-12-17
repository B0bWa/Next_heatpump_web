"""De motor: zet de rekenkern op zoals de HA-integratie dat doet, en pollt."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Callable

from . import hacompat

hacompat.install()

from .config import Config, entity_map  # noqa: E402
from .history import History  # noqa: E402
from . import weather as weather_mod  # noqa: E402
from . import controls_api  # noqa: E402
from .controls_api import ControlError  # noqa: E402
from .core.adaptive import Adaptive  # noqa: E402
from .core.controls import REG_SILENT_COMP_FREQ, Controls, Settings  # noqa: E402
from .core.coordinator import NextCoordinator  # noqa: E402
from .core.diagnostics_report import Diagnostics  # noqa: E402
from .core.learning import Learning  # noqa: E402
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
        self.data_dir = data_dir
        self.version = "?"
        self.ext = entity_map(cfg)
        self.history: History | None = None
        self.mqtt = None
        self.weather_error: str | None = None
        self._weather_task: asyncio.Task | None = None
        self._report_day: str | None = None

    # ── opbouw (spiegel van _async_finish_setup in de integratie) ──
    def _make_coordinator(self):
        c = self.cfg
        ext = self.ext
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
        if self.cfg.read_only:
            # Alles wat schrijft loopt via can_write/write_register(/write_parameter): dichtzetten.
            coordinator.can_write = lambda _address: False
            coordinator.write_register = lambda *_a, **_k: False
            coordinator.write_bit = lambda *_a, **_k: False
            coordinator.write_param = lambda *_a, **_k: None
            _LOGGER.warning("Alleen uitlezen: de webapp schrijft niet naar de pomp en de slimme regeling stuurt niets")
        await coordinator.energy.async_load()
        settings = Settings(self.hass, ENTRY_ID)
        await settings.async_load()
        ext = self.ext
        coordinator.controls = Controls(self.hass, coordinator, settings)
        coordinator.controls.weather_entity = ext.get("weather")
        coordinator.controls.room_entity = ext.get("room")
        coordinator.controls.phase_entity = ext.get("phase_current")
        adaptive = Adaptive(self.hass, coordinator.controls, ENTRY_ID)
        await adaptive.async_load()
        adaptive.price_entity = ext.get("price")
        adaptive.solar_entity = ext.get("solar")
        coordinator.controls.adaptive = adaptive
        if self.cfg.latitude is not None and self.cfg.longitude is not None:
            self.hass.config.latitude = float(self.cfg.latitude)
            self.hass.config.longitude = float(self.cfg.longitude)
        learning = Learning(self.hass, coordinator.controls, ENTRY_ID)
        await learning.async_load()
        coordinator.controls.learning = learning
        diagnostics = Diagnostics(self.hass, coordinator, ENTRY_ID)
        await diagnostics.async_load()
        coordinator.diagnostics = diagnostics
        coordinator.async_add_listener(self._notify)
        self.coordinator = coordinator
        self.history = await self.hass.async_add_executor_job(History, self.data_dir)
        mqtt_cfg = self.cfg.mqtt or {}
        if mqtt_cfg.get("host"):
            from .mqtt import MqttBridge  # noqa: PLC0415

            self.mqtt = MqttBridge(self, mqtt_cfg)
            self.add_listener(self.mqtt.notify)

    # ── poll-lus ──
    async def _loop(self) -> None:
        while True:
            start = time.monotonic()
            await self.coordinator.async_refresh()
            self.last_poll = time.time()
            await self._after_poll()
            elapsed = time.monotonic() - start
            await asyncio.sleep(max(1.0, self.cfg.scan_interval - elapsed))

    async def _after_poll(self) -> None:
        c = self.coordinator
        try:
            if c.last_update_success and c.data and self.history is not None:
                extra = {"room": c.controls._room_temperature(), "phase": c.controls._phase_current()}
                self.history.sample(c.data, extra)
                if self.history.due():
                    await self.hass.async_add_executor_job(self.history.flush)
            await self._weekly_report()
        except Exception:  # noqa: BLE001 - geschiedenis/rapport mag de lus nooit breken
            _LOGGER.exception("Fout na het uitlezen")

    async def _weekly_report(self) -> None:
        """Maandag 08:05 het weekrapport, zoals in de HA-integratie."""
        now = hacompat.dt_util.now()
        today = now.strftime("%Y-%m-%d")
        if (now.weekday() != 0 or (now.hour, now.minute) < (8, 5) or self._report_day == today
                or not self.coordinator.controls.settings.get("report_enabled")):
            return
        self._report_day = today
        last = (self.coordinator.diagnostics.last_report or {}).get("time", "")
        if str(last).startswith(today):
            return
        await self.coordinator.diagnostics.async_generate()
        self._notify()

    async def _weather_loop(self) -> None:
        import aiohttp  # noqa: PLC0415

        lat, lon = float(self.cfg.latitude), float(self.cfg.longitude)
        last_fetch = 0.0
        async with aiohttp.ClientSession() as session:
            while True:
                weather_mod.update_sun(self.hass, lat, lon)
                if time.monotonic() - last_fetch >= weather_mod.INTERVAL or last_fetch == 0:
                    try:
                        weather_mod.apply(self.hass, await weather_mod.fetch(session, lat, lon))
                        self.weather_error = None
                        last_fetch = time.monotonic()
                    except Exception as err:  # noqa: BLE001
                        self.weather_error = str(err) or type(err).__name__
                        _LOGGER.warning("Weer ophalen mislukt: %s", self.weather_error)
                        last_fetch = time.monotonic() - weather_mod.INTERVAL + 120  # over 2 min opnieuw
                await asyncio.sleep(60)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="nexthp-poll")
        if self.ext.get("weather") and self._weather_task is None:
            self._weather_task = asyncio.create_task(self._weather_loop(), name="nexthp-weather")
        if self.mqtt is not None:
            self.mqtt.start()

    async def async_stop(self) -> None:
        for task in (self._task, self._weather_task):
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        self._task = self._weather_task = None
        if self.mqtt is not None:
            await self.mqtt.stop()
        if self.history is not None:
            await self.hass.async_add_executor_job(self.history.flush)
        c = self.coordinator
        if c is not None:
            await self.hass.async_flush_saves()
            await c.energy.async_save()
            if c.controls and c.controls.adaptive:
                await c.controls.adaptive.async_save()
            if c.controls and c.controls.learning:
                await c.controls.learning.async_save()
            if c.diagnostics:
                await c.diagnostics.async_save()
            client = getattr(c, "_client", None)
            if client is not None:
                try:
                    client.close()
                except Exception:  # noqa: BLE001
                    pass
        await self.hass.async_close()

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
        if self.cfg.read_only:
            raise ControlError("Alleen uitlezen: bedienen staat uit")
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
        if self.cfg.read_only:
            raise ControlError("Alleen uitlezen: bedienen staat uit")
        c = self.coordinator
        settings = c.controls.settings
        clean = {k: controls_api.setting_value(k, v) for k, v in changes.items()}
        merged = {k: clean.get(k, settings.get(k)) for k in ("curve_min", "curve_max", "pg_limit", "pg_release")}
        if merged["curve_min"] > merged["curve_max"]:
            raise ControlError("De minimale aanvoer moet lager zijn dan de maximale")
        if merged["pg_release"] >= merged["pg_limit"]:
            raise ControlError("Vrijgeven moet lager zijn dan ingrijpen")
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
            "read_only": bool(self.cfg.read_only),
            "guard": dict(getattr(c.controls, "guard_info", {}) or {}),
            "adaptive": dict(getattr(c.controls.adaptive, "info", {}) or {}) if c.controls.adaptive else {},
            "model": dict(getattr(c.controls.adaptive, "model_info", {}) or {}) if c.controls.adaptive else {},
            "inputs": self.inputs_state(),
            "learning": self.learning_state(),
        }

    def learning_state(self) -> dict:
        lrn = getattr(self.coordinator.controls, "learning", None)
        if lrn is None:
            return {}
        fc = {k: v for k, v in lrn.forecast_info.items() if k != "hours"}
        cop = {k: v for k, v in lrn.cop_info.items() if k != "buckets"}
        return {"forecast": fc, "advice": lrn.advice, "cop": cop, "defrost": lrn.defrost_info,
                "delay_min": lrn.delay_min, "delay": lrn.delay_fit, "insights": lrn.insights,
                "located": lrn._location() is not None}

    def inputs_state(self) -> dict:
        """Welke externe waarden er zijn, met hun laatste waarde (voor de pagina)."""
        c = self.coordinator
        out: dict = {}
        if self.ext.get("room"):
            out["room"] = c.controls._room_temperature()
            st = self.hass.states.get(self.ext["room"])
            out["room_setpoint"] = st.attributes.get("temperature") if st else None
        if self.ext.get("phase_current"):
            out["phase_current"] = c.controls._phase_current()
        for key in ("power", "energy", "price", "solar"):
            if self.ext.get(key):
                st = self.hass.states.get(self.ext[key])
                out[key] = st.state if st else None
        w = self.hass.states.get(self.ext.get("weather")) if self.ext.get("weather") else None
        if self.ext.get("weather"):
            attrs = w.attributes if w else {}
            temps = [f["temperature"] for f in (attrs.get("forecast") or [])[:24]
                     if isinstance(f.get("temperature"), (int, float))]
            out["weather"] = {
                "temperature": attrs.get("temperature"), "wind_speed": attrs.get("wind_speed"),
                "cloud_coverage": attrs.get("cloud_coverage"),
                "min_24h": min(temps) if temps else None, "max_24h": max(temps) if temps else None,
                "error": self.weather_error,
            }
            sun = self.hass.states.get("sun.sun")
            out["sun_elevation"] = sun.attributes.get("elevation") if sun else None
        if self.mqtt is not None:
            out["mqtt"] = {"connected": self.mqtt.connected, "error": self.mqtt.last_error,
                           "base_topic": self.mqtt.base}
        return out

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
