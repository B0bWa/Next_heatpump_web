"""Bediening vanuit de webpagina: wat mag er geschreven worden, en hoe.

Twee soorten:
- pompinstellingen: gaan direct naar een register van de pomp (via Modbus of Tuya);
- regelinstellingen: stooklijn en nachtstand, bewaard in de webapp zelf en
  toegepast door de gedeelde rekenkern (dezelfde code als de HA-integratie).
"""
from __future__ import annotations

import re

from . import hacompat

hacompat.install()

from .core import const  # noqa: E402

_SELECTS = {spec[1]: (spec[0], spec[2]) for spec in const.SELECT_REGISTERS}
_NUMBERS = {spec[1]: spec for spec in const.NUMBER_REGISTERS}

# key → (datasleutel, register, soort, extra)
PUMP_CONTROLS: dict[str, dict] = {
    "onoff": {"data": "ON/OFF", "reg": const.SWITCH_REGISTER, "kind": "bool", "label": "Warmtepomp aan"},
    "mode": {"data": "Mode", "reg": _SELECTS["Mode"][0], "kind": "select",
             "options": _SELECTS["Mode"][1], "label": "Modus"},
    "running_mode": {"data": "Running Mode", "reg": _SELECTS["Running Mode"][0], "kind": "select",
                     "options": _SELECTS["Running Mode"][1], "label": "Werkstand"},
    "set_heating": {"data": "Temp. Set Heating", "reg": _NUMBERS["Temp. Set Heating"][0], "kind": "number",
                    "min": 20, "max": 60, "step": 1, "unit": "°C", "label": "Setpoint verwarming"},
    "set_hot_water": {"data": "Temp.Set Hot Water", "reg": _NUMBERS["Temp.Set Hot Water"][0], "kind": "number",
                      "min": 20, "max": 75, "step": 1, "unit": "°C", "label": "Setpoint tapwater"},
    "set_cooling": {"data": "Temp. Set Cooling", "reg": _NUMBERS["Temp. Set Cooling"][0], "kind": "number",
                    "min": 7, "max": 25, "step": 1, "unit": "°C", "label": "Setpoint koelen"},
    "pump_curve": {"data": "Heating Setting Curve", "reg": _SELECTS["Heating Setting Curve"][0],
                   "kind": "select", "options": _SELECTS["Heating Setting Curve"][1],
                   "label": "Stooklijn van de pomp zelf"},
}

# Regelinstellingen (bewaard in de webapp). Alleen deze mag de pagina wijzigen.
SETTINGS_SPEC: dict[str, dict] = {
    "curve_enabled": {"kind": "bool", "label": "Stooklijn van de webapp"},
    "curve_supply_at_minus10": {"kind": "number", "min": 25, "max": 60, "step": 1, "unit": "°C",
                                "label": "Aanvoer bij −10 °C buiten"},
    "curve_supply_at_15": {"kind": "number", "min": 20, "max": 50, "step": 1, "unit": "°C",
                           "label": "Aanvoer bij 15 °C buiten"},
    "curve_supply_at_minus5": {"kind": "number", "min": 0, "max": 60, "step": 1, "unit": "°C",
                          "label": "Aanvoer bij −5 °C buiten (0 = rechte lijn)"},
    "curve_supply_at_0": {"kind": "number", "min": 0, "max": 60, "step": 1, "unit": "°C",
                     "label": "Aanvoer bij 0 °C buiten (0 = rechte lijn)"},
    "curve_supply_at_5": {"kind": "number", "min": 0, "max": 60, "step": 1, "unit": "°C",
                     "label": "Aanvoer bij 5 °C buiten (0 = rechte lijn)"},
    "curve_supply_at_10": {"kind": "number", "min": 0, "max": 60, "step": 1, "unit": "°C",
                      "label": "Aanvoer bij 10 °C buiten (0 = rechte lijn)"},
    "curve_outdoor_avg_h": {"kind": "number", "min": 0.5, "max": 6, "step": 0.5, "unit": "uur",
                            "label": "Traagheid buitentemperatuur"},
    "curve_min": {"kind": "number", "min": 20, "max": 50, "step": 1, "unit": "°C", "label": "Minimale aanvoer"},
    "curve_max": {"kind": "number", "min": 25, "max": 60, "step": 1, "unit": "°C", "label": "Maximale aanvoer"},
    "night_enabled": {"kind": "bool", "label": "Nachtstand"},
    "night_start": {"kind": "time", "label": "Nachtstand van"},
    "night_end": {"kind": "time", "label": "Nachtstand tot"},
    "night_max_freq": {"kind": "number", "min": 20, "max": 70, "step": 1, "unit": "Hz",
                       "label": "Compressor maximaal 's nachts"},
    "night_max_fan": {"kind": "number", "min": 0, "max": 60, "step": 1, "unit": "Hz",
                      "label": "Ventilator maximaal 's nachts (0 = niet aanpassen)"},
    # stooklijn-correcties (met weer / kamertemperatuur)
    "wind_factor": {"kind": "number", "min": 0, "max": 2, "step": 0.1, "unit": "°C per 10 km/h",
                    "label": "Windcorrectie"},
    "room_factor": {"kind": "number", "min": 0, "max": 5, "step": 0.5, "unit": "°C per °C",
                    "label": "Kamercorrectie"},
    # slimme regeling
    "adaptive_mode": {"kind": "select", "options": ["Uit", "Meekijken", "Actief"], "label": "Slimme regeling"},
    "follow_thermostat": {"kind": "bool", "label": "Setpoint van de thermostaat volgen"},
    "room_target": {"kind": "number", "min": 15, "max": 25, "step": 0.5, "unit": "°C", "label": "Comforttemperatuur"},
    "setback_temp": {"kind": "number", "min": 12, "max": 25, "step": 0.5, "unit": "°C", "label": "Nachttemperatuur"},
    "comfort_start": {"kind": "time", "label": "Comfort vanaf"},
    "comfort_end": {"kind": "time", "label": "Comfort tot"},
    "pi_kp": {"kind": "number", "min": 0.5, "max": 10, "step": 0.5, "unit": "K/K", "label": "Versterking (Kp)"},
    "pi_ti": {"kind": "number", "min": 0.5, "max": 24, "step": 0.5, "unit": "h", "label": "Integratietijd"},
    "coast_threshold": {"kind": "number", "min": 0, "max": 3, "step": 0.1, "unit": "°C",
                        "label": "Afremmen bij te warm"},
    "price_enabled": {"kind": "bool", "label": "Prijssturing"},
    "price_boost": {"kind": "number", "min": 0, "max": 2, "step": 0.1, "unit": "°C", "label": "Goedkope uren hoger"},
    "price_reduce": {"kind": "number", "min": 0, "max": 2, "step": 0.1, "unit": "°C", "label": "Dure uren lager"},
    "price_fraction": {"kind": "number", "min": 5, "max": 45, "step": 5, "unit": "%",
                       "label": "Aandeel goedkope/dure uren"},
    # fasebewaking
    "pg_enabled": {"kind": "bool", "label": "Fasebewaking (automatisch)"},
    "pg_manual": {"kind": "bool", "label": "Handmatig zuinig"},
    "pg_allow_off": {"kind": "bool", "label": "Pomp mag helemaal uit"},
    "pg_limit": {"kind": "number", "min": 5, "max": 63, "step": 0.5, "unit": "A", "label": "Ingrijpen boven"},
    "pg_release": {"kind": "number", "min": 5, "max": 63, "step": 0.5, "unit": "A", "label": "Vrijgeven onder"},
    "pg_freq": {"kind": "number", "min": 20, "max": 60, "step": 1, "unit": "Hz", "label": "Compressorgrens zuinig"},
    # fase 6: weersverwachting en lerende COP
    "forecast_lead_h": {"kind": "number", "min": 0, "max": 12, "step": 1, "unit": "uur",
                        "label": "Vooruitkijken met de weersverwachting (0 = uit)"},
    "cop_optimize": {"kind": "bool", "label": "Aanvoer optimaliseren op geleerde COP"},
    # rapport
    "report_enabled": {"kind": "bool", "label": "Weekrapport (maandag 08:05)"},
}

_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)(:([0-5]\d))?$")


class ControlError(ValueError):
    """Ongeldige waarde of niet mogelijk; de tekst gaat naar de gebruiker."""


def _number(spec: dict, value) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError) as err:
        raise ControlError("Geen geldig getal") from err
    if not spec["min"] <= v <= spec["max"]:
        raise ControlError(f"Kies een waarde tussen {spec['min']} en {spec['max']}")
    step = spec.get("step", 1)
    return int(round(v)) if step >= 1 else round(round(v / step) * step, 2)


def pump_register_value(key: str, value) -> tuple[int, int]:
    """Controleer een pompinstelling; geeft (register, registerwaarde)."""
    spec = PUMP_CONTROLS.get(key)
    if spec is None:
        raise ControlError("Onbekende instelling")
    kind = spec["kind"]
    if kind == "bool":
        return spec["reg"], 1 if value in (True, 1, "1", "true", "on", "aan") else 0
    if kind == "select":
        if value not in spec["options"]:
            raise ControlError("Onbekende keuze")
        return spec["reg"], int(spec["options"][value])
    return spec["reg"], int(_number(spec, value))


def setting_value(key: str, value):
    """Controleer een regelinstelling; geeft de waarde zoals de kern hem bewaart."""
    spec = SETTINGS_SPEC.get(key)
    if spec is None:
        raise ControlError("Onbekende instelling")
    kind = spec["kind"]
    if kind == "bool":
        if not isinstance(value, bool):
            raise ControlError("Kies aan of uit")
        return value
    if kind == "select":
        if value not in spec["options"]:
            raise ControlError("Onbekende keuze")
        return value
    if kind == "time":
        m = _TIME.match(str(value))
        if not m:
            raise ControlError("Gebruik uu:mm")
        return f"{int(m.group(1)):02d}:{m.group(2)}:{m.group(4) or '00'}"
    return _number(spec, value)


def options_for(coordinator, key: str) -> list[str] | None:
    """Keuzes die bij deze verbinding mogelijk zijn (Tuya kent er minder)."""
    spec = PUMP_CONTROLS[key]
    if spec["kind"] != "select":
        return None
    options = list(spec["options"])
    if getattr(coordinator, "transport", "modbus") == "tuya":
        from .core import tuya  # noqa: PLC0415

        if key == "mode":
            options = [o for o in options if spec["options"][o] in tuya.MODE_TO_TUYA]
        elif key == "pump_curve":
            options = [o for o in options if spec["options"][o] in tuya.CURVE_FROM_INT]
    return options
