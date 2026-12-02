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
    # Externe waarden (komen in fase 5 via MQTT / Open-Meteo)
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
}


def _coerce(name: str, value):
    kind = {f.name: f.type for f in fields(Config)}[name]
    if kind in ("int", int):
        return int(value)
    if kind in ("bool", bool):
        return str(value).lower() in ("1", "true", "yes", "ja", "on")
    return value


def load(data_dir: str = DATA_DIR) -> Config:
    raw: dict = {}
    path = os.path.join(data_dir, CONFIG_FILE)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    # Home Assistant-add-on: opties staan in /data/options.json
    options = os.path.join(data_dir, "options.json")
    if os.path.exists(options):
        with open(options, encoding="utf-8") as fh:
            raw = {**json.load(fh), **raw}
    known = {f.name for f in fields(Config)}
    cfg = Config(**{k: _coerce(k, v) for k, v in raw.items() if k in known and k != "external"},
                 external=raw.get("external") or {})
    for name, env in _ENV.items():
        if os.environ.get(env):
            setattr(cfg, name, _coerce(name, os.environ[env]))
    return cfg


def save(cfg: Config, data_dir: str = DATA_DIR) -> None:
    os.makedirs(data_dir, exist_ok=True)
    path = os.path.join(data_dir, CONFIG_FILE)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(asdict(cfg), fh, indent=2)
    os.replace(tmp, path)
