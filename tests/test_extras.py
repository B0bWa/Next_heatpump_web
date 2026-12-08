"""Geschiedenis, weer, MQTT."""
from __future__ import annotations

import asyncio
import json
import socket
import time
from datetime import datetime, timedelta, timezone

import pytest

from nexthp_web import simulator
from nexthp_web.config import Config, entity_map
from nexthp_web.engine import Engine
from nexthp_web.history import History
from nexthp_web.mqtt import MqttBridge, build_state, parse_input
from nexthp_web.weather import parse, sun_elevation

simulator.enable()


# ── geschiedenis ─────────────────────────────────────────────────────────
def test_history_daily_and_series(tmp_path):
    h = History(str(tmp_path))
    start = time.time() - 2 * 86400
    heat = elec = 50.0
    for i in range(2 * 1440):
        heat += 4 / 60
        elec += 1 / 60
        h._last_sample = 0
        h.sample({"Ambient Temp. T1": 5, "Compressor Running Frequency": 40, "COP": 4.0,
                  "Season Heat": heat, "Season Electrical Energy": elec}, {"room": 20.5}, now=start + i * 60)
    h.flush()
    days = h.daily(3)
    full = [d for d in days if d["elec_kwh"] > 20]
    assert full and full[0]["cop"] == pytest.approx(4.0, abs=0.05)
    assert full[0]["run_h"] == pytest.approx(24, abs=0.1)
    s = h.series("24h")
    assert len(s["t"]) > 200 and s["room"][-1] == 20.5


def test_history_ignores_counter_reset(tmp_path):
    h = History(str(tmp_path))
    t0 = time.time() - 3600
    for i, (heat, elec) in enumerate([(10, 2), (11, 2.25), (0, 0), (1, 0.25)]):  # teller begint opnieuw
        h._last_sample = 0
        h.sample({"Season Heat": heat, "Season Electrical Energy": elec}, now=t0 + i * 60)
    h.flush()
    today = h.daily(1)[-1]
    assert today["heat_kwh"] == 2 and today["elec_kwh"] == 0.5


# ── weer ─────────────────────────────────────────────────────────────────
def test_weather_parse_and_sun():
    attrs = parse({"current": {"temperature_2m": 3.2, "wind_speed_10m": 22.0, "cloud_cover": 80, "time": "x"},
                   "hourly": {"time": ["a", "b"], "temperature_2m": [1.0, -1.5]}})
    assert attrs["wind_speed"] == 22.0 and attrs["wind_speed_unit"] == "km/h"
    assert attrs["forecast"][1]["temperature"] == -1.5
    noon = sun_elevation(52.1, 5.1, datetime(2026, 6, 21, 11, 40, tzinfo=timezone.utc))
    night = sun_elevation(52.1, 5.1, datetime(2026, 6, 21, 23, 0, tzinfo=timezone.utc))
    assert 60 < noon < 63 and night < 0


async def test_weather_feeds_wind_correction(tmp_path):
    cfg = Config(host="sim", weather_enabled=True, latitude=52.1, longitude=5.1)
    engine = Engine(cfg, str(tmp_path))
    await engine.async_setup()
    from nexthp_web import weather

    weather.apply(engine.hass, {"temperature": 2, "wind_speed": 30, "wind_speed_unit": "km/h"})
    await engine.async_set_settings({"wind_factor": 1.0})
    await engine.coordinator.async_refresh()
    curve = engine.controls_state()["curve"]
    assert curve["wind_correction"] == 3.0
    await engine.async_stop()


# ── MQTT ─────────────────────────────────────────────────────────────────
def test_parse_input():
    assert parse_input(b"21.5", None) == (21.5, {})
    assert parse_input(b'{"temperature": 20.1, "humidity": 50}', None)[0] == 20.1
    assert parse_input(b'{"a": {"current_l1": 7.5}}', "a.current_l1")[0] == 7.5


def test_entity_map_from_mqtt():
    cfg = Config(mqtt={"host": "x", "inputs": {"room": {"topic": "t/room"}, "power": {"topic": ""}}})
    assert entity_map(cfg) == {"room": "climate.mqtt_room"}


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
async def broker():
    amqtt = pytest.importorskip("amqtt.broker")
    port = _free_port()
    b = amqtt.Broker({"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}},
                      "auth": {"allow-anonymous": True}, "sys_interval": 0})
    await b.start()
    yield port
    try:
        await asyncio.wait_for(b.shutdown(), 5)
    except Exception:  # noqa: BLE001 - testbroker opruimen mag niet blijven hangen
        pass


async def test_mqtt_end_to_end(tmp_path, broker):
    import aiomqtt

    simulator.SIM.regs[0x0307] = 0          # werkstand Standaard
    mqtt_cfg = {"host": "127.0.0.1", "port": broker, "base_topic": "wp", "discovery": True,
                "inputs": {"room": {"topic": "huis/kamer"}, "phase_current": {"topic": "p1/l1", "key": "current"}}}
    engine = Engine(Config(host="sim", mqtt=mqtt_cfg), str(tmp_path))
    await engine.async_setup()
    engine.start()
    try:
        async with aiomqtt.Client("127.0.0.1", port=broker) as client:
            await client.subscribe("wp/state")
            await client.subscribe("homeassistant/#")
            for _ in range(50):
                if engine.mqtt.ready:
                    break
                await asyncio.sleep(0.1)
            assert engine.mqtt.connected
            await client.publish("huis/kamer", "20.7")
            await client.publish("p1/l1", json.dumps({"current": 12.5}))
            await client.publish("wp/set/running_mode", "Eco")
            got_state = got_discovery = None
            async with asyncio.timeout(15):
                async for msg in client.messages:
                    if str(msg.topic) == "wp/state":
                        got_state = json.loads(msg.payload)
                        if (got_state.get("running_mode") == "Eco"
                                and engine.coordinator.controls._phase_current() is not None):
                            break
                    elif str(msg.topic).startswith("homeassistant/"):
                        got_discovery = str(msg.topic)
            assert got_discovery is not None
            assert got_state["running_mode"] == "Eco" and simulator.SIM.regs[0x0307] == 2
            c = engine.coordinator.controls
            assert c._room_temperature() == 20.7
            assert c._phase_current() == 12.5
    finally:
        await engine.async_stop()


async def test_build_state_without_data(tmp_path):
    engine = Engine(Config(host="sim"), str(tmp_path))
    bridge = MqttBridge(engine, {"host": "x"})
    assert bridge.base == "warmtepomp"
    assert build_state(engine)["connected"] == "OFF"


async def test_learning_in_webapp(tmp_path):
    engine = Engine(Config(host="sim", latitude=52.1, longitude=5.1), str(tmp_path))
    await engine.async_setup()
    lrn = engine.coordinator.controls.learning
    lrn._forecast_next = float("inf")                       # geen netwerk in de test
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    lrn.set_forecast({"hourly": {
        "time": [(now + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(30)],
        "temperature_2m": [3.0] * 30, "relative_humidity_2m": [90] * 30,
        "wind_speed_10m": [15] * 30, "cloud_cover": [80] * 30}})
    await engine.coordinator.async_refresh()
    st = engine.controls_state()["learning"]
    assert st["located"] and st["forecast"]["min_24h"] == 3.0
    assert st["delay_min"] == 30 and st["insights"][0]["category"] == "gebouwmodel"
    await engine.async_set_settings({"forecast_lead_h": 3, "cop_optimize": True})
    assert engine.coordinator.controls.settings.get("forecast_lead_h") == 3
    await engine.async_stop()


def test_heat_kw_is_power_not_counter():
    from nexthp_web.history import _heat_kw

    d = {"Compressor Running Frequency": 40, "Water Flow": 20, "Water Inlet Temp. T6": 30,
         "Water Outlet Temp. T7": 35, "Heat Produced": 1234.5}
    assert _heat_kw(d) == pytest.approx(20 / 60 * 4.18 * 5, rel=0.02)
    assert _heat_kw({**d, "Compressor Running Frequency": 0}) == 0.0
