"""Webserver: pagina, REST-API, websocket en login."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import time
from dataclasses import asdict

from aiohttp import WSMsgType, web

from . import config as config_mod
from . import meta
from .controls_api import ControlError
from .engine import Engine

_LOGGER = logging.getLogger(__name__)
STATIC = os.path.join(os.path.dirname(__file__), "static")
COOKIE = "nexthp_session"
SESSION_DAYS = 30
VERSION = "0.2.2"

APP_KEY = web.AppKey("nexthp", dict)


def _clean(value):
    """Maak een waarde geschikt voor JSON (geen NaN, sets, datums)."""
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else round(value, 3)
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_clean(v) for v in value]
    if value is None or isinstance(value, (bool, int, str)):
        return value
    return str(value)


# ── sessies ──────────────────────────────────────────────────────────────
def _secret(data_dir: str) -> bytes:
    path = os.path.join(data_dir, ".secret")
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except FileNotFoundError:
        os.makedirs(data_dir, exist_ok=True)
        key = secrets.token_bytes(32)
        with open(path, "wb") as fh:
            fh.write(key)
        os.chmod(path, 0o600)
        return key


def _sign(state: dict, issued: int) -> str:
    # Het wachtwoord zit in de handtekening: na een wachtwoordwijziging
    # vervallen alle bestaande sessies.
    msg = f"{issued}:{state['cfg'].password}".encode()
    return f"{issued}.{hmac.new(state['secret'], msg, hashlib.sha256).hexdigest()}"


def _session_ok(state: dict, request: web.Request) -> bool:
    if not state["cfg"].password:
        return True
    if request.headers.get("X-Ingress-Path") and request.remote == "172.30.32.2":
        return True  # via Home Assistant-ingress: HA heeft al ingelogd
    token = request.cookies.get(COOKIE, "")
    try:
        issued = int(token.split(".", 1)[0])
    except ValueError:
        return False
    if time.time() - issued > SESSION_DAYS * 86400:
        return False
    return hmac.compare_digest(token, _sign(state, issued))


@web.middleware
async def auth_middleware(request: web.Request, handler):
    state = request.app[APP_KEY]
    open_paths = ("/api/login", "/api/session")
    if request.path.startswith("/api/") and request.path not in open_paths:
        if not _session_ok(state, request):
            raise web.HTTPUnauthorized(text="Niet ingelogd")
    return await handler(request)


# ── handlers ─────────────────────────────────────────────────────────────
async def index(request: web.Request) -> web.FileResponse:
    return web.FileResponse(os.path.join(STATIC, "index.html"),
                            headers={"Cache-Control": "no-cache"})


async def session(request: web.Request) -> web.Response:
    state = request.app[APP_KEY]
    return web.json_response({
        "logged_in": _session_ok(state, request),
        "password_required": bool(state["cfg"].password),
        "configured": state["cfg"].configured,
        "version": VERSION,
    })


async def login(request: web.Request) -> web.Response:
    state = request.app[APP_KEY]
    body = await request.json()
    await asyncio.sleep(0.5)  # remt raden af
    if not hmac.compare_digest(str(body.get("password", "")), state["cfg"].password):
        raise web.HTTPUnauthorized(text="Wachtwoord klopt niet")
    resp = web.json_response({"ok": True})
    resp.set_cookie(COOKIE, _sign(state, int(time.time())), max_age=SESSION_DAYS * 86400,
                    httponly=True, samesite="Strict")
    return resp


async def logout(request: web.Request) -> web.Response:
    resp = web.json_response({"ok": True})
    resp.del_cookie(COOKIE)
    return resp


def _snapshot(state: dict, with_meta: bool) -> dict:
    engine: Engine | None = state.get("engine")
    data = (engine.coordinator.data if engine and engine.coordinator else None) or {}
    dhw = data.get("DHW Tank Temp.")
    if isinstance(dhw, (int, float)) and dhw <= -40:   # -50 = geen tapwatervoeler
        data = {**data, "DHW Tank Temp.": None}
    out = {
        "type": "state",
        "status": engine.status() if engine else {"connected": False, "error": "Nog niet ingesteld"},
        "data": _clean(data),
        "controls": _clean(engine.controls_state()) if engine else {},
    }
    if engine:
        out["controls"]["write_allowed"] = _write_allowed(state)
    if with_meta:
        out["meta"] = meta.build(data.keys())
        out["values_nl"] = meta.VALUES_NL
    return out


async def api_state(request: web.Request) -> web.Response:
    return web.json_response(_snapshot(request.app[APP_KEY], True), dumps=_dumps)


def _dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


async def api_ws(request: web.Request) -> web.WebSocketResponse:
    state = request.app[APP_KEY]
    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(request)
    queue: asyncio.Queue = asyncio.Queue(maxsize=1)
    known: set = set()

    def _push() -> None:
        if queue.empty():
            queue.put_nowait(True)

    state["clients"].add(_push)
    state["sockets"].add(ws)
    try:
        await ws.send_str(_dumps(_snapshot(state, True)))
        engine = state.get("engine")
        if engine and engine.coordinator and engine.coordinator.data:
            known = set(engine.coordinator.data)

        async def _reader():
            async for msg in ws:
                if msg.type == WSMsgType.ERROR:
                    break

        reader = asyncio.create_task(_reader())
        while not ws.closed and not reader.done():
            getter = asyncio.create_task(queue.get())
            done, _ = await asyncio.wait({getter, reader}, return_when=asyncio.FIRST_COMPLETED)
            if getter not in done:
                getter.cancel()
                break
            engine = state.get("engine")
            keys = set(engine.coordinator.data or {}) if engine and engine.coordinator else set()
            new_keys = bool(keys - known)
            known |= keys
            await ws.send_str(_dumps(_snapshot(state, new_keys)))
        reader.cancel()
    finally:
        state["clients"].discard(_push)
        state["sockets"].discard(ws)
    return ws


def _write_allowed(state: dict, request: web.Request | None = None) -> bool:
    """Bedienen kan pas als er een wachtwoord is (of via HA-ingress / simulator)."""
    if state["cfg"].password or state.get("simulate"):
        return True
    return bool(request is not None and request.headers.get("X-Ingress-Path")
                and request.remote == "172.30.32.2")


async def _control(request: web.Request, action) -> web.Response:
    state = request.app[APP_KEY]
    if not _write_allowed(state, request):
        raise web.HTTPForbidden(text="Stel eerst een wachtwoord in (Instellingen) voordat je de pomp bedient.")
    engine: Engine | None = state.get("engine")
    if engine is None or engine.coordinator is None:
        raise web.HTTPConflict(text="De webapp is nog niet met een pomp verbonden")
    body = await request.json()
    try:
        await action(engine, body)
    except ControlError as err:
        return web.json_response({"ok": False, "message": str(err)}, status=400)
    return web.json_response({"ok": True})


async def api_pump(request: web.Request) -> web.Response:
    return await _control(request, lambda e, b: e.async_write_pump(str(b.get("key")), b.get("value")))


async def api_settings(request: web.Request) -> web.Response:
    async def _set(engine, body):
        if not isinstance(body, dict) or not body:
            raise ControlError("Niets om te wijzigen")
        await engine.async_set_settings(body)
    return await _control(request, _set)


async def api_config_get(request: web.Request) -> web.Response:
    cfg = request.app[APP_KEY]["cfg"]
    data = asdict(cfg)
    data["password"] = ""
    data["password_set"] = bool(cfg.password)
    data["local_key"] = "" if cfg.local_key else ""
    data["local_key_set"] = bool(cfg.local_key)
    return web.json_response(data)


async def api_config_set(request: web.Request) -> web.Response:
    """Verbinding (opnieuw) instellen vanaf de pagina."""
    state = request.app[APP_KEY]
    body = await request.json()
    cfg = state["cfg"]
    allowed = {"connection", "host", "port", "slave", "scan_interval", "device_id", "protocol"}
    for key in allowed & body.keys():
        setattr(cfg, key, config_mod._coerce(key, body[key]))
    if body.get("local_key"):
        cfg.local_key = str(body["local_key"])
    if body.get("password"):
        cfg.password = str(body["password"])
    cfg.scan_interval = max(5, cfg.scan_interval)
    config_mod.save(cfg, state["data_dir"])
    await restart_engine(request.app)
    resp = web.json_response({"ok": True})
    if body.get("password"):
        resp.set_cookie(COOKIE, _sign(state, int(time.time())), max_age=SESSION_DAYS * 86400,
                        httponly=True, samesite="Strict")
    return resp


async def api_test(request: web.Request) -> web.Response:
    """Verbindingstest: kan de gateway bereikt worden en antwoordt de pomp?"""
    body = await request.json()
    host, port = str(body.get("host", "")), int(body.get("port") or 502)
    slave = int(body.get("slave") or 1)
    if request.app[APP_KEY].get("simulate"):
        return web.json_response({"ok": True, "message": "Simulator: verbinding gelukt."})

    def _probe():
        from pymodbus.client import ModbusTcpClient

        client = ModbusTcpClient(host=host, port=port, timeout=3, retries=1)
        try:
            if not client.connect():
                return False, f"Geen verbinding met {host}:{port}. Klopt het IP-adres en staat de gateway aan?"
            result = client.read_holding_registers(address=0, count=1, device_id=slave)
            if result.isError():
                return False, "De gateway is bereikbaar, maar de pomp antwoordt niet. Controleer de RS485-draden, baudrate en de TFT/EW11-schakelaar."
            return True, "Verbinding gelukt: de pomp antwoordt."
        except Exception as err:  # noqa: BLE001
            return False, f"Fout: {err}"
        finally:
            client.close()

    ok, message = await asyncio.get_running_loop().run_in_executor(None, _probe)
    return web.json_response({"ok": ok, "message": message})


# ── motor starten/stoppen ────────────────────────────────────────────────
async def restart_engine(app: web.Application) -> None:
    state = app[APP_KEY]
    old: Engine | None = state.get("engine")
    if old is not None:
        await old.async_stop()
        state["engine"] = None
    cfg = state["cfg"]
    if not cfg.configured:
        return
    engine = Engine(cfg, state["data_dir"])
    await engine.async_setup()

    def _fanout() -> None:
        for push in list(state["clients"]):
            push()

    engine.add_listener(_fanout)
    engine.start()
    state["engine"] = engine


async def _on_startup(app: web.Application) -> None:
    await restart_engine(app)


async def _on_shutdown(app: web.Application) -> None:
    """Open pagina's direct loslaten, anders wacht stoppen tot Docker hem afschiet."""
    from aiohttp import WSCloseCode  # noqa: PLC0415

    for ws in list(app[APP_KEY]["sockets"]):
        await ws.close(code=WSCloseCode.GOING_AWAY, message=b"herstart")


async def _on_cleanup(app: web.Application) -> None:
    engine = app[APP_KEY].get("engine")
    if engine is not None:
        await engine.async_stop()


def create_app(cfg, data_dir: str, simulate: bool = False) -> web.Application:
    app = web.Application(middlewares=[auth_middleware])
    app[APP_KEY] = {
        "cfg": cfg, "data_dir": data_dir, "secret": _secret(data_dir),
        "engine": None, "clients": set(), "sockets": set(), "simulate": simulate,
    }
    app.router.add_get("/", index)
    app.router.add_get("/api/session", session)
    app.router.add_post("/api/login", login)
    app.router.add_post("/api/logout", logout)
    app.router.add_get("/api/state", api_state)
    app.router.add_get("/api/ws", api_ws)
    app.router.add_get("/api/config", api_config_get)
    app.router.add_post("/api/config", api_config_set)
    app.router.add_post("/api/test", api_test)
    app.router.add_post("/api/pump", api_pump)
    app.router.add_post("/api/settings", api_settings)
    app.router.add_static("/static/", STATIC)
    app.on_startup.append(_on_startup)
    app.on_shutdown.append(_on_shutdown)
    app.on_cleanup.append(_on_cleanup)
    return app
