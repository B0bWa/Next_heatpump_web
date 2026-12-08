"""Beschrijving van de waarden (eenheid, Nederlandse naam, groep) voor de webpagina."""
from __future__ import annotations

from . import hacompat

hacompat.install()

from .core import const  # noqa: E402

# Nederlandse namen voor de waarden die op het overzicht staan.
LABELS_NL = {
    "Ambient Temp. T1": "Buitentemperatuur",
    "Water Outlet Temp. T7": "Aanvoer",
    "Water Inlet Temp. T6": "Retour",
    "Temp. Set Heating": "Setpoint verwarming",
    "DHW Tank Temp.": "Boiler / tapwater",
    "Compressor Running Frequency": "Compressor",
    "Compressor Target Frequency": "Compressor doel",
    "Fan Running Speed": "Ventilator",
    "Water Flow": "Debiet",
    "Water Pump Speed PWM": "Circulatiepomp",
    "Unit Input Power": "Opgenomen vermogen",
    "Unit Input Current": "Stroom",
    "Unit Input Voltage": "Spanning",
    "Electrical Power Used": "Elektrisch vermogen",
    "Heat Produced": "Warmte geleverd (teller)",
    "COP": "COP nu",
    "COP Today": "COP vandaag",
    "COP 24h": "COP 24 uur",
    "COP 7d": "COP 7 dagen",
    "SCOP": "SCOP",
    "Exhaust Temp. T5": "Persgas (T5)",
    "Suction Temp. T4": "Zuiggas (T4)",
    "Outer Coil Temp. T2": "Verdamper buiten (T2)",
    "Inner Coil Temp. T3": "Condensor (T3)",
    "High Pressure Saturation Temp.": "Hoge druk (verzadigd)",
    "Low Pressure Saturation Temp.": "Lage druk (verzadigd)",
    "Compressor IPM Temp.": "Compressor-elektronica (IPM)",
    "EEV Open Step": "Expansieventiel",
    "Defrosts Today": "Ontdooiingen vandaag",
    "Compressor Starts": "Compressorstarts",
    "Compressor Run Hours": "Draaiuren compressor",
    "Connection Quality": "Verbindingskwaliteit",
    "Mode": "Modus",
    "Running Mode": "Werkstand",
    "ON/OFF": "Aan/uit",
    "Program Version": "Firmware",
    "Unit Power Consumption": "Energieteller pomp",
    "Electrical Energy": "Elektriciteit vandaag",
    "Boiler Possibly Active": "CV-ketel bijverwarming",
    # Tuya en berekende waarden
    "Unit Temperature Control Mode": "Regelen op",
    "Hot Water Setting Curve": "Stooklijn tapwater",
    "Heating Setting Curve": "Stooklijn verwarming",
    "EVI Valve Open Step": "EVI-ventiel",
    "Running Status: System Frosting": "Ontdooien",
    "Running Status: Unit Operation": "Compressor draait",
    "Temp.Set Hot Water": "Setpoint tapwater",
    "Economizer Inlet Temp. T8": "Economizer in (T8)",
    "Economizer Outlet Temp. T9": "Economizer uit (T9)",
    "B Phase Input Current": "Stroom fase B",
    "C Phase Input Current": "Stroom fase C",
    "B Phase Input Voltage": "Spanning fase B",
    "C Phase Input Voltage": "Spanning fase C",
    "Fault Code": "Storingscode",
    "Electrical Power Source": "Bron elektrisch vermogen",
    "Defrost Heat": "Warmteverlies ontdooien (teller)",
    "Defrost Count": "Ontdooiingen totaal",
    "Defrost Time": "Ontdooitijd vandaag",
    "Boiler Detection": "CV-ketel herkenning",
    "COP Method": "COP-berekening",
    "COP 1h": "COP 1 uur",
    "Season Heat": "Warmte dit seizoen",
    "Season Electrical Energy": "Elektriciteit dit seizoen",
    "Active Faults": "Actieve storingen",
    "Health Issues": "Aandachtspunten",
    "Health Status": "Gezondheid",
}

# Vertaling van tekstwaarden (alleen weergave)
VALUES_NL = {
    "Off": "Uit", "OFF": "Uit", "On": "Aan", "internal": "intern", "external": "externe meter",
    "Inlet (T6)": "Retour (T6)", "Outlet (T7)": "Aanvoer (T7)",
    "Heating": "Verwarmen", "Cooling": "Koelen", "Hot Water": "Tapwater",
    "Floor Heating": "Vloerverwarming", "Hot Water + Heating": "Tapwater + verwarmen",
    "Hot Water + Cooling": "Tapwater + koelen", "Hot Water + Floor Heating": "Tapwater + vloer",
    "Standard Mode": "Standaard", "Silent Mode": "Stil", "Eco Mode": "Eco", "Turbo Mode": "Turbo",
    "Normal": "Normaal", "Boost": "Boost", "ECO": "Eco",
}

MODE_NL = {
    "Cooling": "Koelen", "Heating": "Verwarmen", "Hot Water": "Tapwater",
    "Floor Heating": "Vloerverwarming", "Hot Water + Cooling": "Tapwater + koelen",
    "Hot Water + Heating": "Tapwater + verwarmen",
    "Hot Water + Floor Heating": "Tapwater + vloerverwarming",
}

_EXTRA_UNITS = {
    "Electrical Power Used": "kW", "Heat Produced": "kWh", "Defrost Heat": "kWh",
    "Electrical Energy": "kWh", "Season Heat": "kWh", "Season Electrical Energy": "kWh",
    "Unit Power Consumption": "kWh", "Compressor Run Hours": "h",
    "Connection Quality": "%", "Defrost Time": "min",
}


def _units() -> dict[str, str]:
    units: dict[str, str] = {}
    tables = [
        const.SENSOR_REGISTERS, const.NUMBER_REGISTERS, const.FAST_EXTRA_SENSOR_REGISTERS,
        const.SLOW_EXTRA_SENSOR_REGISTERS, const.SILENT_MODE_REGISTERS,
        const.ELECTRIC_HEATER_REGISTERS, const.FORCE_VALUE_REGISTERS,
    ]
    for table in tables:
        for spec in table:
            if len(spec) > 2 and isinstance(spec[1], str) and isinstance(spec[2], str):
                units[spec[1]] = spec[2]
    units.update(_EXTRA_UNITS)
    return units


def _group(key: str) -> str:
    if key.startswith("param_"):
        return "Parameters"
    for prefix, group in (
        ("Error", "Storingen"), ("Drive error", "Storingen"), ("Running Status", "Status"),
        ("Status 2", "Status"), ("Unit Control", "Status"), ("Output:", "Relais"),
        ("Input:", "Ingangen"), ("COP", "Energie & COP"), ("SCOP", "Energie & COP"),
        ("SPF", "Energie & COP"), ("Season", "Energie & COP"),
    ):
        if key.startswith(prefix):
            return group
    if "Temp" in key:
        return "Temperaturen"
    return "Overig"


def _params() -> dict[str, dict]:
    out = {}
    for addr, p in const.PARAMETERS.items():
        out[const.param_key(addr)] = {
            "label": f"{p['code']} {p['name']}", "unit": p.get("unit"),
            "options": {str(k): v for k, v in (p.get("options") or {}).items()},
        }
    return out


def build(keys) -> dict[str, dict]:
    units = _units()
    params = _params()
    meta = {}
    for key in keys:
        if key in params:
            m = dict(params[key])
        else:
            m = {"label": LABELS_NL.get(key, key), "unit": units.get(key)}
        m["group"] = _group(key)
        meta[key] = m
    return meta
