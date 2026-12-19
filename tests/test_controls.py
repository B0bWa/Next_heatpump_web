"""Bediening: pompinstellingen, regelinstellingen, rechten en Tuya-nachtstand."""
from __future__ import annotations

import pytest

from nexthp_web import simulator
from nexthp_web.config import Config
from nexthp_web.controls_api import ControlError
from nexthp_web.engine import Engine
from nexthp_web.server import create_app

simulator.enable()


async def _engine(tmp_path, cfg=None):
    engine = Engine(cfg or Config(host="sim"), str(tmp_path))
    await engine.async_setup()
    await engine.coordinator.async_refresh()
    return engine


async def test_pump_writes_modbus(tmp_path):
    engine = await _engine(tmp_path)
    await engine.async_write_pump("running_mode", "Eco")
    assert simulator.SIM.regs[0x0307] == 2
    await engine.async_write_pump("set_heating", 41)
    assert simulator.SIM.regs[0x0301] == 41
    assert engine.coordinator.data["Temp. Set Heating"] == 41
    with pytest.raises(ControlError):
        await engine.async_write_pump("set_heating", 75)       # buiten bereik
    with pytest.raises(ControlError):
        await engine.async_write_pump("mode", "Sauna")
    with pytest.raises(ControlError):
        await engine.async_write_pump("onbekend", 1)
    await engine.async_stop()


async def test_curve_takes_over_setpoint(tmp_path):
    engine = await _engine(tmp_path)
    await engine.async_set_settings({"curve_enabled": True})
    with pytest.raises(ControlError):
        await engine.async_write_pump("set_heating", 40)
    info = engine.controls_state()["curve"]
    assert info["setpoint"] is not None and info["status"].startswith("actief")
    assert engine.coordinator.data["Heating Setting Curve"] == "Off"
    await engine.async_stop()


async def test_settings_validation(tmp_path):
    engine = await _engine(tmp_path)
    with pytest.raises(ControlError):
        await engine.async_set_settings({"curve_min": 50, "curve_max": 40})
    with pytest.raises(ControlError):
        await engine.async_set_settings({"night_start": "25:00"})
    with pytest.raises(ControlError):
        await engine.async_set_settings({"pg_level": 2})           # interne toestand: niet van buiten
    await engine.async_set_settings({"night_start": "21:30", "night_max_freq": 30})
    s = engine.coordinator.controls.settings
    assert s.get("night_start") == "21:30:00" and s.get("night_max_freq") == 30
    await engine.async_stop()


async def test_writing_needs_password(aiohttp_client, tmp_path):
    app = create_app(Config(host="sim"), str(tmp_path), simulate=False)
    client = await aiohttp_client(app)
    resp = await client.post("/api/pump", json={"key": "running_mode", "value": "Eco"})
    assert resp.status == 403

    app2 = create_app(Config(host="sim", password="geheim"), str(tmp_path / "b"), simulate=False)
    client2 = await aiohttp_client(app2)
    assert (await client2.post("/api/settings", json={"night_enabled": True})).status == 401
    await client2.post("/api/login", json={"password": "geheim"})
    resp = await client2.post("/api/settings", json={"night_enabled": True})
    assert resp.status == 200
    bad = await client2.post("/api/settings", json={"curve_max": 99})
    assert bad.status == 400 and "tussen" in (await bad.json())["message"]


# ── Tuya ─────────────────────────────────────────────────────────────────
class FakeTuyaDevice:
    dps: dict = {}
    writes: list = []

    def __init__(self, *a, **kw):
        pass

    def set_socketTimeout(self, s):
        pass

    def set_socketRetryLimit(self, n):
        pass

    def status(self):
        return {"dps": dict(FakeTuyaDevice.dps)}

    def set_value(self, dp, value):
        FakeTuyaDevice.writes.append((dp, value))
        FakeTuyaDevice.dps[str(dp)] = value
        return {"dps": {str(dp): value}}


@pytest.fixture
def fake_tuya(monkeypatch):
    import tinytuya

    monkeypatch.setattr(tinytuya, "Device", FakeTuyaDevice)
    FakeTuyaDevice.writes = []
    FakeTuyaDevice.dps = {
        "1": True, "2": "heating", "4": 40, "5": "Normal", "11": "OFF", "13": "OFF", "15": 0,
        "16": 240, "20": 55, "21": 30, "22": 35, "23": -1, "24": 60, "26": 5, "35": 37,
        "36": -5, "37": 33, "38": -50, "39": 20, "40": 45, "41": 0, "101": 50,
        "102": 5130, "103": 2340, "104": 9400, "105": 933500,
    }
    return FakeTuyaDevice


async def test_tuya_controls_and_night(tmp_path, fake_tuya):
    cfg = Config(connection="tuya", host="192.0.2.20", device_id="bf1", local_key="k" * 16)
    engine = await _engine(tmp_path, cfg)
    state = engine.controls_state()
    assert "set_cooling" not in state["pump"]                 # via Tuya niet schrijfbaar
    assert state["night_limits"] is False

    await engine.async_write_pump("running_mode", "Boost")
    assert (5, "Boost") in fake_tuya.writes

    # Nachtstand de hele dag (begin = eind): alleen Eco, geen P88/P89
    await engine.async_set_settings({"night_enabled": True, "night_start": "00:00", "night_end": "00:00"})
    assert fake_tuya.dps["5"] == "ECO"
    assert engine.coordinator.controls.settings.get("night_active") is True

    # Uitzetten: oude werkstand terug en de nachtstand echt uit
    await engine.async_set_settings({"night_enabled": False})
    assert engine.coordinator.controls.settings.get("night_active") is False
    assert fake_tuya.dps["5"] == "Boost"
    await engine.async_stop()


async def test_no_hot_water_control_without_sensor(tmp_path, fake_tuya):
    cfg = Config(connection="tuya", host="192.0.2.20", device_id="bf1", local_key="k" * 16)
    engine = await _engine(tmp_path, cfg)                  # dp 38 = -50: geen voeler
    assert "set_hot_water" not in engine.controls_state()["pump"]
    fake_tuya.dps["38"] = 48
    await engine.coordinator.async_refresh()
    assert "set_hot_water" in engine.controls_state()["pump"]
    await engine.async_stop()


async def test_curve_extra_point(tmp_path):
    engine = await _engine(tmp_path)
    s = engine.coordinator.controls.settings
    assert s.get("curve_supply_at_0") == 0                    # standaard rechte lijn
    await engine.async_set_settings({"curve_supply_at_0": 41})
    info = engine.coordinator.controls.calculate_curve({"Ambient Temp. T1": 0.0}, __import__("datetime").datetime.now())
    assert [-10.0, 45.0] in info["curve_points"] and [0.0, 41.0] in info["curve_points"]
    with pytest.raises(ControlError):
        await engine.async_set_settings({"curve_supply_at_5": 61})   # buiten bereik
    await engine.async_set_settings({"curve_supply_at_0": 0})         # weer weg
    assert s.get("curve_supply_at_0") == 0
    await engine.async_stop()
