"""Start de webapp:  python -m nexthp_web"""
from __future__ import annotations

import logging
import os

from aiohttp import web

from . import config as config_mod


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("NEXTHP_LOG", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    from . import logbuf

    logbuf.install()          # ook de allereerste meldingen in het logboek op Diagnose
    data_dir = config_mod.DATA_DIR
    simulate = os.environ.get("NEXTHP_SIMULATE", "").lower() in ("1", "true", "ja")
    cfg = config_mod.load(data_dir)
    if simulate:
        from . import simulator

        simulator.enable()
        cfg.host = cfg.host or "simulator"
        logging.getLogger(__name__).warning("Simulator actief: er wordt geen echte pomp uitgelezen")
    from .server import create_app

    web.run_app(create_app(cfg, data_dir, simulate), port=cfg.web_port, access_log=None,
               shutdown_timeout=3)


if __name__ == "__main__":
    main()
