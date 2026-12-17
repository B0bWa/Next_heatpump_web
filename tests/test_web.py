"""Webapp tegen de simulator: kern, API, login en opslag."""
from __future__ import annotations

import json

import pytest

from nexthp_web import simulator
from nexthp_web.config import Config, load, save
from nexthp_web.engine import Engine
from nexthp_web.server import create_app

simulator.enable()


@pytest.fixture
def data_dir(tmp_path):
    return str(tmp_path)


async def test_engine_reads_and_computes(data_dir):
    engine = Engine(Config(host="sim", scan_interval=5), data_dir)
    await engine.async_setup()
    await engine.coordinator.async_refresh()
    d = engine.coordinator.data
    assert engine.connected
    assert d["Water Outlet Temp. T7"] in (36, 37, 38)
    assert d["Mode"] == "Heating"
    assert d["COP"] is not None          # energie/COP uit de gedeelde kern
    assert "Health Issues" in d          # gezondheidscheck uit de gedeelde kern
    await engine.async_stop()


async def test_storage_survives_restart(data_dir):
    engine = Engine(Config(host="sim"), data_dir)
    await engine.async_setup()
    await engine.coordinator.async_refresh()
    engine.coordinator.controls.settings.set("pg_limit", 19.5)
    await engine.async_stop()            # schrijft uitgestelde opslag weg

    again = Engine(Config(host="sim"), data_dir)
    await again.async_setup()
    assert again.coordinator.controls.settings.get("pg_limit") == 19.5
    await again.async_stop()


def test_config_roundtrip(data_dir, monkeypatch):
    save(Config(host="10.0.0.5", port=8899, password="geheim"), data_dir)
    monkeypatch.setenv("NEXTHP_SCAN_INTERVAL", "15")
    cfg = load(data_dir)
    assert (cfg.host, cfg.port, cfg.password, cfg.scan_interval) == ("10.0.0.5", 8899, "geheim", 15)


async def test_api_state_and_ws(aiohttp_client, data_dir):
    client = await aiohttp_client(create_app(Config(host="sim", scan_interval=5), data_dir, True))
    engine = client.app[next(iter(client.app))]["engine"]  # noqa: F841
    resp = await client.get("/api/state")
    assert resp.status == 200
    body = await resp.json()
    assert body["status"]["transport"] == "modbus"

    ws = await client.ws_connect("/api/ws")
    first = json.loads((await ws.receive()).data)
    assert first["type"] == "state" and "meta" in first
    await ws.close()

    page = await client.get("/")
    assert "Warmtepomp" in await page.text()


async def test_login_required(aiohttp_client, data_dir):
    client = await aiohttp_client(create_app(Config(host="sim", password="geheim"), data_dir, True))
    assert (await client.get("/api/state")).status == 401
    assert (await (await client.get("/api/session")).json())["logged_in"] is False
    assert (await client.post("/api/login", json={"password": "fout"})).status == 401
    assert (await client.post("/api/login", json={"password": "geheim"})).status == 200
    assert (await client.get("/api/state")).status == 200


async def test_setup_from_page(aiohttp_client, data_dir):
    client = await aiohttp_client(create_app(Config(), data_dir, True))
    sess = await (await client.get("/api/session")).json()
    assert sess["configured"] is False
    resp = await client.post("/api/config", json={"host": "192.0.2.7", "port": 502, "scan_interval": 2})
    assert resp.status == 200
    cfg = load(data_dir)
    assert cfg.host == "192.0.2.7" and cfg.scan_interval == 5   # minimaal 5 s
    assert (await (await client.get("/api/session")).json())["configured"] is True


async def test_fresh_install_never_writes(data_dir):
    """Met standaardinstellingen schrijft de webapp niets naar de pomp."""
    simulator.SIM.writes.clear()
    engine = Engine(Config(host="sim"), data_dir)
    await engine.async_setup()
    for _ in range(6):
        await engine.coordinator.async_refresh()
    await engine.async_stop()
    assert simulator.SIM.writes == []


def test_tuya_values_from_real_pump():
    """Ruwe Tuya-waarden zoals een Next R290 (V4.25) ze geeft."""
    from nexthp_web.core import tuya

    def dp(n, raw):
        name, conv = tuya.READ_MAP[n]
        return name, conv(raw)

    assert dp(103, 2340) == ("Unit Input Voltage", 234.0)
    assert dp(102, 5130) == ("Unit Input Current", 5.13)
    assert dp(38, -50) == ("DHW Tank Temp.", None)
    assert dp(38, 48) == ("DHW Tank Temp.", 48.0)


def test_dutch_labels_cover_tuya():
    from nexthp_web.core import tuya
    from nexthp_web.meta import LABELS_NL

    missing = [v[0] for v in tuya.READ_MAP.values() if v[0] not in LABELS_NL]
    assert missing == []


def test_addon_version_matches():
    import pathlib
    import re

    from nexthp_web.server import VERSION

    text = (pathlib.Path(__file__).parent.parent / "warmtepomp" / "config.yaml").read_text()
    assert re.search(r'^version: "([^"]+)"', text, re.M).group(1) == VERSION


async def test_log_page(aiohttp_client, data_dir):
    import logging

    client = await aiohttp_client(create_app(Config(host="sim", password="geheim"), data_dir, True))
    assert (await client.get("/api/log")).status == 401            # alleen na inloggen
    await client.post("/api/login", json={"password": "geheim"})
    await client.post("/api/log/clear", json={})
    log = logging.getLogger("nexthp_web.core.coordinator")
    for _ in range(3):
        log.warning("Gaf op na 2 pogingen voor bereik 0x0000..0x0009")
    log.error("Warmtepomp niet bereikbaar")
    log.info("Verbonden")
    body = await (await client.get("/api/log?level=WARNING")).json()
    msgs = [(e["level"], e["msg"], e["count"], e["name"]) for e in body["entries"]]
    assert ("WARNING", "Gaf op na 2 pogingen voor bereik 0x0000..0x0009", 3, "coordinator") in msgs
    assert ("ERROR", "Warmtepomp niet bereikbaar", 1, "coordinator") in msgs
    assert all(m[0] != "INFO" for m in msgs)
    assert body["counts"] == {"WARNING": 3, "ERROR": 1}
    text = await (await client.get("/api/log.txt")).text()
    assert "Warmtepomp niet bereikbaar" in text and "(x3" in text
    await client.post("/api/log/clear", json={})
    assert (await (await client.get("/api/log?level=INFO")).json())["entries"] == []


async def test_read_only(aiohttp_client, data_dir, monkeypatch):
    """Alleen uitlezen: via de add-on-optie, niet via de pagina, en er wordt nooit geschreven."""
    import os as _os

    with open(_os.path.join(data_dir, "options.json"), "w", encoding="utf-8") as fh:
        json.dump({"read_only": True}, fh)
    save(Config(host="sim", password="geheim"), data_dir)
    cfg = load(data_dir)
    assert cfg.read_only is True
    save(cfg, data_dir)                                    # komt niet in config.json terecht
    with open(_os.path.join(data_dir, "config.json"), encoding="utf-8") as fh:
        assert "read_only" not in json.load(fh)

    writes = []
    monkeypatch.setattr(simulator.SimClient, "write_register",
                        lambda self, *a, **k: writes.append(a) or None, raising=False)
    client = await aiohttp_client(create_app(cfg, data_dir, True))
    await client.post("/api/login", json={"password": "geheim"})
    for _ in range(50):
        body = await (await client.get("/api/state")).json()
        if body["status"]["connected"]:
            break
        import asyncio
        await asyncio.sleep(0.1)
    assert body["controls"]["read_only"] is True and body["controls"]["write_allowed"] is False
    assert body["controls"]["pump"] == {}
    resp = await client.post("/api/pump", json={"key": "power", "value": False})
    assert resp.status == 403 and "Alleen uitlezen" in await resp.text()
    resp = await client.post("/api/settings", json={"pg_manual": True})
    assert resp.status == 403
    resp = await client.post("/api/config", json={"read_only": False})  # pagina kan het niet uitzetten
    assert load(data_dir).read_only is True
    assert writes == []


async def test_ingress_may_control_without_password(aiohttp_client, data_dir, monkeypatch):
    """Via HA-ingress (zonder wachtwoord) mag bedienen; de pagina moet dat ook zo tonen."""
    from nexthp_web import server as srv

    monkeypatch.setattr(srv, "_write_allowed",
                        lambda state, request=None: bool(request is not None and request.headers.get("X-Ingress-Path")))
    client = await aiohttp_client(create_app(Config(host="sim"), data_dir, False))
    body = await (await client.get("/api/state", headers={"X-Ingress-Path": "/x"})).json()
    assert body["controls"]["write_allowed"] is True
    body = await (await client.get("/api/state")).json()
    assert body["controls"]["write_allowed"] is False
