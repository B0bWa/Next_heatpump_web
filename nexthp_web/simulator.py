"""Nep-warmtepomp voor proefdraaien en tests (NEXTHP_SIMULATE=1).

Gedraagt zich als een Modbus-gateway met een draaiende R290-unit. De
waarden variëren een beetje, zodat de pagina beweegt.
"""
from __future__ import annotations

import math
import time


class _Result:
    def __init__(self, registers=None, error=False):
        self.registers = registers or []
        self._error = error

    def isError(self):
        return self._error


class SimUnit:
    def __init__(self) -> None:
        self.regs: dict[int, int] = {}
        self.writes: list[tuple[int, int]] = []
        for a in range(0x0000, 0x000A):
            self.regs[a] = 0
        self.regs[0x0000] = 0x4000           # Unit Operation
        self.regs[0x0027] = 45
        for a in range(0x0040, 0x005E):
            self.regs[a] = 20
        for a in range(0x00FA, 0x0100):
            self.regs[a] = 50
        for a in range(0x0100, 0x0210):
            self.regs[a] = 1
        self.regs[0x0116] = (-7) & 0xFFFF
        self.regs[0x0177] = 3                # R290
        for a in range(0x0300, 0x031A):
            self.regs[a] = 1
        for a in (0x0330, 0x0331, 0x0332, 0x033E):
            self.regs[a] = 0
        for a in range(0x0360, 0x0364):
            self.regs[a] = 100
        for a in range(0x0800, 0x081A):
            self.regs[a] = 1
        # Een gewone winterdag
        self.regs.update({
            0x0040: 48, 0x0041: 38, 0x0042: 210, 0x0045: 52, 0x0046: 61,
            0x0047: 41, 0x0048: 39, 0x0049: (-6) & 0xFFFF, 0x004A: 3,
            0x004B: (-2) & 0xFFFF, 0x004C: 37, 0x004D: 1, 0x004E: 62,
            0x004F: 32, 0x0050: 37, 0x0054: 48, 0x0057: 72, 0x0058: 21,
            0x005A: 231, 0x005B: 520, 0x005C: 118, 0x005D: 1834, 0x0085: 3250,
            0x0158: 70, 0x0159: 60, 0x0163: 5, 0x0164: 30, 0x0204: 90,
            0x0300: 12, 0x0301: 38, 0x0302: 50, 0x0303: 35,
            0x0304: 1, 0x0305: 1, 0x0307: 0, 0x0314: 0,
        })
        self._t0 = time.time()

    def _wobble(self) -> None:
        t = (time.time() - self._t0) / 60
        self.regs[0x0040] = int(48 + 6 * math.sin(t))
        self.regs[0x0050] = int(37 + math.sin(t / 2))
        self.regs[0x005C] = int(118 + 15 * math.sin(t))


SIM = SimUnit()


class SimClient:
    """Vervanger van pymodbus.client.ModbusTcpClient."""

    def __init__(self, host=None, port=None, timeout=None, retries=None, **kw):
        self.connected = False

    def connect(self):
        self.connected = True
        return True

    def close(self):
        self.connected = False

    def read_holding_registers(self, address, count=1, device_id=1, **kw):
        SIM._wobble()
        vals = []
        for a in range(address, address + count):
            if a not in SIM.regs:
                return _Result(error=True)
            vals.append(SIM.regs[a])
        return _Result(vals)

    def write_register(self, address, value, device_id=1, **kw):
        SIM.writes.append((address, value))
        SIM.regs[address] = value & 0xFFFF
        return _Result([value])


def enable() -> None:
    import pymodbus.client

    from . import hacompat

    hacompat.install()
    from .core import coordinator

    pymodbus.client.ModbusTcpClient = SimClient
    coordinator.REQUEST_DELAY = 0
    coordinator.REQUEST_DELAY_JITTER = 0
