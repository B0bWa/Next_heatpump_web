"""Haal de rekenkern over uit een checkout van next_heatpump_homey.

Gebruik:  python tools/sync_core.py ../next_heatpump_homey

Kopieert alleen de modules zonder HA-entiteiten. De HA-afhankelijkheden in
die modules worden opgevangen door nexthp_web/hacompat.py. Het commit-id van
de bron komt in nexthp_web/core/SOURCE, zodat altijd te zien is welke versie
van de integratie de webapp gebruikt.
"""
from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys

MODULES = [
    "const.py", "hhi_registers.py", "coordinator.py", "energy.py",
    "controls.py", "adaptive.py", "diagnostics_report.py", "tuya.py", "learning.py",
    "schema.py",
]

# Gedeelde frontend: het processchema (zelfde bestand als de HA-kaart)
FRONTEND = [("frontend/next-homey-schema.js", "static/next-homey-schema.js")]

HEADER = (
    "# ─── Overgenomen uit B0bWa/next_heatpump_homey ({ref}). Niet hier wijzigen:\n"
    "# ─── pas het aan in de integratie en draai tools/sync_core.py.\n"
)


def main(src_repo: str) -> None:
    src = pathlib.Path(src_repo) / "custom_components" / "next_heatpump_homey"
    dst = pathlib.Path(__file__).resolve().parent.parent / "nexthp_web" / "core"
    ref = subprocess.run(
        ["git", "-C", src_repo, "describe", "--always", "--dirty"],
        capture_output=True, text=True, check=False,
    ).stdout.strip() or "onbekend"
    dst.mkdir(parents=True, exist_ok=True)
    for name in MODULES:
        text = (src / name).read_text(encoding="utf-8")
        (dst / name).write_text(HEADER.format(ref=ref) + text, encoding="utf-8")
    for name, target in FRONTEND:
        text = (src / name).read_text(encoding="utf-8")
        head = HEADER.format(ref=ref).replace("# ", "// ")
        (dst.parent / target).write_text(head + text, encoding="utf-8")
    shutil.copy(src / "manifest.json", dst / "manifest.json")
    (dst / "__init__.py").write_text('"""Rekenkern, gedeeld met de HA-integratie."""\n', encoding="utf-8")
    (dst / "SOURCE").write_text(ref + "\n", encoding="utf-8")
    print(f"Kern bijgewerkt naar {ref} ({len(MODULES)} modules)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "../next_heatpump_homey")
