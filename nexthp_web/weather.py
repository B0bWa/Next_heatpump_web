"""Weer van Open-Meteo (gratis, zonder sleutel) en de zonnestand.

Zet de waarden onder dezelfde namen als in Home Assistant, zodat de
rekenkern ze op dezelfde manier leest:
- weather.open_meteo: temperature, wind_speed (km/h), cloud_coverage, forecast
- sun.sun: elevation (graden boven de horizon)
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timezone

import aiohttp

from .config import WEATHER_ENTITY

_LOGGER = logging.getLogger(__name__)
URL = "https://api.open-meteo.com/v1/forecast"
INTERVAL = 900  # 15 minuten


def sun_elevation(lat: float, lon: float, when: datetime) -> float:
    """Hoogte van de zon in graden (NOAA-benadering, nauwkeurig tot ~0,5°)."""
    when = when.astimezone(timezone.utc)
    doy = when.timetuple().tm_yday
    hour = when.hour + when.minute / 60 + when.second / 3600
    g = 2 * math.pi / 365 * (doy - 1 + (hour - 12) / 24)
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    solar_minutes = hour * 60 + eqtime + 4 * lon
    ha = math.radians(solar_minutes / 4 - 180)
    lat_r = math.radians(lat)
    cos_zen = math.sin(lat_r) * math.sin(decl) + math.cos(lat_r) * math.cos(decl) * math.cos(ha)
    return round(90 - math.degrees(math.acos(max(-1.0, min(1.0, cos_zen)))), 1)


def parse(payload: dict) -> dict:
    """Open-Meteo-antwoord → attributen zoals een HA-weerentiteit."""
    cur = payload.get("current") or {}
    hourly = payload.get("hourly") or {}
    forecast = [
        {"datetime": t, "temperature": temp}
        for t, temp in zip(hourly.get("time") or [], hourly.get("temperature_2m") or [])
    ]
    return {
        "temperature": cur.get("temperature_2m"),
        "wind_speed": cur.get("wind_speed_10m"),
        "wind_speed_unit": "km/h",
        "cloud_coverage": cur.get("cloud_cover"),
        "forecast": forecast[:48],
        "updated": cur.get("time"),
    }


async def fetch(session: aiohttp.ClientSession, lat: float, lon: float) -> dict:
    params = {
        "latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}",
        "current": "temperature_2m,wind_speed_10m,cloud_cover",
        "hourly": "temperature_2m", "forecast_days": "2", "timezone": "auto",
        "wind_speed_unit": "kmh",
    }
    async with session.get(URL, params=params, timeout=aiohttp.ClientTimeout(total=20)) as resp:
        resp.raise_for_status()
        return parse(await resp.json())


def apply(hass, attributes: dict | None) -> None:
    if attributes is None:
        hass.states.async_set(WEATHER_ENTITY, "unavailable", {})
    else:
        hass.states.async_set(WEATHER_ENTITY, "ok", attributes)


def update_sun(hass, lat: float, lon: float, now: datetime | None = None) -> None:
    elevation = sun_elevation(lat, lon, now or datetime.now(timezone.utc))
    hass.states.async_set("sun.sun", "above_horizon" if elevation > 0 else "below_horizon",
                          {"elevation": elevation})
