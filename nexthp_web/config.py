"""Instellingen van de webapp: /data/config.json, aan te vullen met omgevingsvariabelen."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields

DATA_DIR = os.environ.get("NEXTHP_DATA", "/data")
CONFIG_FILE = "config.json"


@dataclass
class Config:
    # Verbinding met de warmtepomp
    connection: str = "modbus"          # "modbus" of "tuya"
    host: str = ""                      # IP-adres van de EW11 / NE2-D11 of de Tuya-module
    port: int = 502
    slave: int = 1
    scan_interval: int = 30             # seconden
    param_interval: int = 60            # minuten tussen het herlezen van P/L-parameters
    expert_mode: bool = False           # schrijven van P/L-parameters toestaan
    # Alleen voor Tuya
    device_id: str = ""
    local_key: str = ""
    protocol: str = "3.4"
    # Webserver
    web_port: int = 8099
    password: str = ""                  # leeg = geen login (alleen in een vertrouwd netwerk)
    # Alleen uitlezen: nooit naar de pomp schrijven. Alleen via de add-on-optie of NEXTHP_READ_ONLY,
    # bewust niet via de webpagina (dan kan iemand met het wachtwoord het niet terugzetten).
    read_only: bool = False
    # Weer van Open-Meteo (gratis, zonder sleutel) voor windcorrectie en zonnestand
    weather_enabled: bool = False
    latitude: float | None = None
    longitude: float | None = None
    # MQTT: externe waarden binnenhalen en (optioneel) alles doorgeven aan Home Assistant
    mqtt: dict = field(default_factory=dict)
    # Gevorderd: eigen entiteitsnamen voor externe waarden (overschrijft MQTT)
    external: dict = field(default_factory=dict)

    @property
    def configured(self) -> bool:
        if self.connection == "tuya":
            return bool(self.host and self.device_id and self.local_key)
        return bool(self.host)


_ENV = {
    "connection": "NEXTHP_CONNECTION", "host": "NEXTHP_HOST", "port": "NEXTHP_PORT",
    "slave": "NEXTHP_SLAVE", "scan_interval": "NEXTHP_SCAN_INTERVAL",
    "device_id": "NEXTHP_DEVICE_ID", "local_key": "NEXTHP_LOCAL_KEY",
    "protocol": "NEXTHP_PROTOCOL", "web_port": "NEXTHP_WEB_PORT",
    "password": "NEXTHP_PASSWORD",
    "latitude": "NEXTHP_LATITUDE", "longitude": "NEXTHP_LONGITUDE",
}

# Externe waarden die via MQTT binnen kunnen komen → entiteitsnaam voor de rekenkern
MQTT_INPUTS = {
    "room": ("climate.mqtt_room", "°C", "Kamertemperatuur"),
    "room_setpoint": (None, "°C", "Thermostaat-setpoint"),
    "phase_current": ("sensor.mqtt_phase_current", "A", "Stroom op de fase van de pomp"),
    "power": ("sensor.mqtt_power", "W", "Vermogen pomp (externe meter)"),
    "energy": ("sensor.mqtt_energy", "kWh", "Energieteller pomp (externe meter)"),
    "price": ("sensor.mqtt_price", "€/kWh", "Stroomprijs (met prijslijst)"),
    "solar": ("sensor.mqtt_solar", "W", "Zonnepanelen"),
}
WEATHER_ENTITY = "weather.open_meteo"


def entity_map(cfg: "Config") -> dict:
    """Welke entiteit de kern voor elke externe waarde gebruikt."""
    out: dict = {}
    if cfg.weather_enabled and cfg.latitude is not None and cfg.longitude is not None:
        out["weather"] = WEATHER_ENTITY
    inputs = (cfg.mqtt or {}).get("inputs") or {}
    if (cfg.mqtt or {}).get("host"):
        for key, (entity, _unit, _label) in MQTT_INPUTS.items():
            if entity and (inputs.get(key) or {}).get("topic"):
                out["room" if key == "room" else key] = entity
    out.update({k: v for k, v in (cfg.external or {}).items() if v})
    return out


def _coerce(name: str, value):
    kind = {f.name: f.type for f in fields(Config)}[name]
    if kind in ("int", int):
        return int(value)
    if kind in ("bool", bool):
        return str(value).lower() in ("1", "true", "yes", "ja", "on")
    if kind == "float | None":
        return None if value in (None, "") else float(value)
    return value


def load(data_dir: str = DATA_DIR) -> Config:
    raw: dict = {}
    path = os.path.join(data_dir, CONFIG_FILE)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    # Home Assistant-add-on: opties staan in /data/options.json
    raw.pop("read_only", None)          # niet uit config.json: alleen add-on-optie of omgeving
    addon: dict = {}
    options = os.path.join(data_dir, "options.json")
    if os.path.exists(options):
        with open(options, encoding="utf-8") as fh:
            addon = json.load(fh)
            raw = {**addon, **raw}
    known = {f.name for f in fields(Config)}
    dicts = ("external", "mqtt")
    cfg = Config(**{k: _coerce(k, v) for k, v in raw.items() if k in known and k not in dicts},
                 external=raw.get("external") or {}, mqtt=raw.get("mqtt") or {})
    for name, env in _ENV.items():
        if os.environ.get(env):
            setattr(cfg, name, _coerce(name, os.environ[env]))
    cfg.read_only = (_coerce("read_only", addon.get("read_only", False))
                     or _coerce("read_only", os.environ.get("NEXTHP_READ_ONLY", "")))
    return cfg


def save(cfg: Config, data_dir: str = DATA_DIR) -> None:
    os.makedirs(data_dir, exist_ok=True)
    path = os.path.join(data_dir, CONFIG_FILE)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        data = asdict(cfg)
        data.pop("read_only", None)
        json.dump(data, fh, indent=2)
    os.replace(tmp, path)
