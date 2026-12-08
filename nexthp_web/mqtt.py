"""MQTT: externe waarden binnenhalen en de pomp doorgeven aan Home Assistant.

In:  per externe waarde een topic (getal, of JSON met een sleutel).
Uit: <basis>/state (JSON), <basis>/status (online/offline) en, als gewenst,
     Home Assistant MQTT-discovery met sensoren en bediening.
Bediening: <basis>/set/<sleutel> (zie COMMANDS).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time

from .config import MQTT_INPUTS
from .controls_api import ControlError
from .history import _heat_kw

_LOGGER = logging.getLogger(__name__)

# state-sleutel → (datasleutel of functie, naam, eenheid, device_class, state_class)
SENSORS = {
    "outdoor": ("Ambient Temp. T1", "Buitentemperatuur", "°C", "temperature", "measurement"),
    "supply": ("Water Outlet Temp. T7", "Aanvoer", "°C", "temperature", "measurement"),
    "return": ("Water Inlet Temp. T6", "Retour", "°C", "temperature", "measurement"),
    "setpoint": ("Temp. Set Heating", "Setpoint verwarming", "°C", "temperature", "measurement"),
    "compressor": ("Compressor Running Frequency", "Compressor", "Hz", "frequency", "measurement"),
    "fan": ("Fan Running Speed", "Ventilator", "Hz", "frequency", "measurement"),
    "flow": ("Water Flow", "Debiet", "L/min", None, "measurement"),
    "power": ("Electrical Power Used", "Elektrisch vermogen", "kW", "power", "measurement"),
    "heat": (lambda d: _heat_kw(d), "Warmte geleverd", "kW", "power", "measurement"),
    "cop": ("COP", "COP nu", None, None, "measurement"),
    "cop_today": ("COP Today", "COP vandaag", None, None, "measurement"),
    "cop_24h": ("COP 24h", "COP 24 uur", None, None, "measurement"),
    "heat_energy": ("Season Heat", "Warmte (teller)", "kWh", "energy", "total_increasing"),
    "elec_energy": ("Season Electrical Energy", "Elektriciteit (teller)", "kWh", "energy", "total_increasing"),
}
BINARY = {
    "running": ("Compressor draait", "running"),
    "defrost": ("Ontdooien", None),
    "connected": ("Verbonden met de pomp", "connectivity"),
    "night_active": ("Nachtstand actief", None),
    "phase_guard": ("Fasebewaking actief", None),
}
# /set/<sleutel> → ("pump", key) of ("setting", key)
COMMANDS = {
    "onoff": ("pump", "onoff"),
    "mode": ("pump", "mode"),
    "running_mode": ("pump", "running_mode"),
    "set_heating": ("pump", "set_heating"),
    "curve_enabled": ("setting", "curve_enabled"),
    "night_enabled": ("setting", "night_enabled"),
    "pg_manual": ("setting", "pg_manual"),
    "adaptive_mode": ("setting", "adaptive_mode"),
}


def build_state(engine) -> dict:
    c = engine.coordinator
    d = (c.data if c else None) or {}
    s = c.controls.settings if c and c.controls else None
    out = {k: (spec[0](d) if callable(spec[0]) else d.get(spec[0])) for k, spec in SENSORS.items()}
    out.update({
        "onoff": "ON" if d.get("ON/OFF") else "OFF",
        "mode": d.get("Mode"),
        "running_mode": d.get("Running Mode"),
        "running": "ON" if (d.get("Compressor Running Frequency") or 0) > 0 else "OFF",
        "defrost": "ON" if d.get("Running Status: System Frosting") else "OFF",
        "connected": "ON" if engine.connected else "OFF",
        "health": d.get("Health Status") or ("Waarschuwing" if d.get("Health Issues") else "OK"),
    })
    if s is not None:
        out.update({
            "curve_enabled": "ON" if s.get("curve_enabled") else "OFF",
            "night_enabled": "ON" if s.get("night_enabled") else "OFF",
            "pg_manual": "ON" if s.get("pg_manual") else "OFF",
            "adaptive_mode": s.get("adaptive_mode"),
            "night_active": "ON" if s.get("night_active") else "OFF",
            "phase_guard": "ON" if s.get("pg_level") else "OFF",
        })
    return out


def parse_input(payload: bytes, key: str | None) -> tuple[object, dict]:
    """Getal, tekst of JSON → (waarde, attributen)."""
    text = payload.decode("utf-8", "replace").strip()
    try:
        obj = json.loads(text)
    except ValueError:
        return text, {}
    if isinstance(obj, dict):
        attrs = dict(obj)
        if key:
            value = obj
            for part in key.split("."):
                value = value.get(part) if isinstance(value, dict) else None
        else:
            value = next((obj[k] for k in ("value", "state", "temperature", "current", "power") if k in obj), None)
        return value, attrs
    return obj, {}


class MqttBridge:
    def __init__(self, engine, settings: dict) -> None:
        self.engine = engine
        self.cfg = settings
        self.base = (settings.get("base_topic") or "warmtepomp").strip("/")
        self.discovery = settings.get("discovery", True)
        self.connected = False
        self.ready = False          # verbonden én geabonneerd
        self.last_error: str | None = None
        self._task: asyncio.Task | None = None
        self._changed = asyncio.Event()
        self._room: dict = {}

    # ── binnenkomend ──
    def handle_input(self, name: str, payload: bytes) -> None:
        conf = (self.cfg.get("inputs") or {}).get(name) or {}
        value, attrs = parse_input(payload, conf.get("key"))
        entity, unit, _label = MQTT_INPUTS[name]
        unit = conf.get("unit") or unit
        states = self.engine.hass.states
        if name in ("room", "room_setpoint"):
            # Eén thermostaat-entiteit, zoals een climate in HA
            field = "current_temperature" if name == "room" else "temperature"
            try:
                self._room[field] = float(value)
            except (TypeError, ValueError):
                return
            states.async_set("climate.mqtt_room", "heat", dict(self._room))
            return
        attrs = {**attrs, "unit_of_measurement": unit}
        states.async_set(entity, value if value is not None else "unknown", attrs)

    async def handle_command(self, key: str, payload: bytes) -> None:
        if key not in COMMANDS:
            return
        kind, target = COMMANDS[key]
        text = payload.decode("utf-8", "replace").strip()
        value: object = text
        if text.upper() in ("ON", "OFF"):
            value = text.upper() == "ON"
        elif key == "set_heating":
            value = float(text)
        try:
            if kind == "pump":
                await self.engine.async_write_pump(target, value)
            else:
                await self.engine.async_set_settings({target: value})
            _LOGGER.info("MQTT: %s → %s", key, text)
        except (ControlError, ValueError) as err:
            _LOGGER.warning("MQTT-opdracht %s=%s geweigerd: %s", key, text, err)

    # ── discovery ──
    def discovery_messages(self) -> list[tuple[str, dict]]:
        dev = {"identifiers": [f"nexthp_web_{self.base}"], "name": "Warmtepomp (webapp)",
               "manufacturer": "Heative / Adlar", "model": "Next R290 / Aurora II", "sw_version": self.engine.version}
        common = {"availability_topic": f"{self.base}/status", "device": dev,
                  "state_topic": f"{self.base}/state"}
        msgs = []
        uid = f"nexthp_{self.base}"
        for key, (_d, name, unit, dclass, sclass) in SENSORS.items():
            cfg = {**common, "name": name, "unique_id": f"{uid}_{key}",
                   "value_template": f"{{{{ value_json.{key} }}}}", "state_class": sclass}
            if unit:
                cfg["unit_of_measurement"] = unit
            if dclass:
                cfg["device_class"] = dclass
            msgs.append((f"homeassistant/sensor/{uid}/{key}/config", cfg))
        msgs.append((f"homeassistant/sensor/{uid}/health/config",
                     {**common, "name": "Gezondheid", "unique_id": f"{uid}_health",
                      "value_template": "{{ value_json.health }}", "icon": "mdi:stethoscope"}))
        for key, (name, dclass) in BINARY.items():
            cfg = {**common, "name": name, "unique_id": f"{uid}_{key}",
                   "value_template": f"{{{{ value_json.{key} }}}}"}
            if dclass:
                cfg["device_class"] = dclass
            if key == "connected":
                cfg.pop("availability_topic")
            msgs.append((f"homeassistant/binary_sensor/{uid}/{key}/config", cfg))
        switches = {"onoff": "Warmtepomp", "curve_enabled": "Stooklijn (webapp)",
                    "night_enabled": "Nachtstand", "pg_manual": "Handmatig zuinig"}
        for key, name in switches.items():
            msgs.append((f"homeassistant/switch/{uid}/{key}/config", {
                **common, "name": name, "unique_id": f"{uid}_sw_{key}",
                "value_template": f"{{{{ value_json.{key} }}}}", "command_topic": f"{self.base}/set/{key}"}))
        pump = self.engine.controls_state().get("pump", {})
        for key, name in (("mode", "Modus"), ("running_mode", "Werkstand")):
            if key in pump:
                msgs.append((f"homeassistant/select/{uid}/{key}/config", {
                    **common, "name": name, "unique_id": f"{uid}_sel_{key}", "options": pump[key]["options"],
                    "value_template": f"{{{{ value_json.{key} }}}}", "command_topic": f"{self.base}/set/{key}"}))
        msgs.append((f"homeassistant/select/{uid}/adaptive_mode/config", {
            **common, "name": "Slimme regeling", "unique_id": f"{uid}_sel_adaptive_mode",
            "options": ["Uit", "Meekijken", "Actief"], "value_template": "{{ value_json.adaptive_mode }}",
            "command_topic": f"{self.base}/set/adaptive_mode"}))
        if "set_heating" in pump:
            msgs.append((f"homeassistant/number/{uid}/set_heating/config", {
                **common, "name": "Setpoint verwarming (instellen)", "unique_id": f"{uid}_num_set_heating",
                "min": 20, "max": 60, "step": 1, "unit_of_measurement": "°C", "mode": "box",
                "value_template": "{{ value_json.setpoint }}", "command_topic": f"{self.base}/set/set_heating"}))
        return msgs

    # ── lus ──
    def notify(self) -> None:
        self._changed.set()

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="nexthp-mqtt")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self) -> None:
        import aiomqtt  # noqa: PLC0415

        delay = 5
        inputs = {name: conf for name, conf in (self.cfg.get("inputs") or {}).items()
                  if name in MQTT_INPUTS and (conf or {}).get("topic")}
        while True:
            try:
                async with aiomqtt.Client(
                    hostname=self.cfg["host"], port=int(self.cfg.get("port") or 1883),
                    username=self.cfg.get("username") or None, password=self.cfg.get("password") or None,
                    identifier=f"nexthp-web-{self.base}",
                    will=aiomqtt.Will(f"{self.base}/status", "offline", retain=True),
                ) as client:
                    self.connected, self.last_error, delay = True, None, 5
                    _LOGGER.info("MQTT verbonden met %s", self.cfg["host"])
                    await client.publish(f"{self.base}/status", "online", retain=True)
                    if self.discovery:
                        for topic, payload in self.discovery_messages():
                            await client.publish(topic, json.dumps(payload), retain=True)
                    topics = {conf["topic"]: name for name, conf in inputs.items()}
                    for topic in topics:
                        await client.subscribe(topic)
                    await client.subscribe(f"{self.base}/set/#")
                    self.ready = True
                    publisher = asyncio.create_task(self._publisher(client))
                    try:
                        async for msg in client.messages:
                            topic = str(msg.topic)
                            if topic.startswith(f"{self.base}/set/"):
                                await self.handle_command(topic.rsplit("/", 1)[-1], msg.payload)
                            elif topic in topics:
                                self.handle_input(topics[topic], msg.payload)
                    finally:
                        publisher.cancel()
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 - opnieuw proberen
                self.connected = self.ready = False
                self.last_error = str(err)
                _LOGGER.warning("MQTT: %s (opnieuw over %s s)", err, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 300)

    async def _publisher(self, client) -> None:
        last = 0.0
        while True:
            await self._changed.wait()
            self._changed.clear()
            wait = 2 - (time.monotonic() - last)
            if wait > 0:
                await asyncio.sleep(wait)
            last = time.monotonic()
            await client.publish(f"{self.base}/state", json.dumps(build_state(self.engine), default=str),
                                 retain=True)
