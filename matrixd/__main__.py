import argparse
import asyncio
import logging
from pathlib import Path

from .app import Options, run


def main() -> None:
    p = argparse.ArgumentParser(prog="matrixd", description="LED matrix display daemon")
    p.add_argument("--emulator", action="store_true", help="no hardware; show the panel in the browser preview")
    p.add_argument("--data-dir", type=Path, default=Path("data"), help="where settings and tokens are stored")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--user", default="matrix", help="user to drop root privileges to after matrix init")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if a.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(run(Options(a.data_dir, a.emulator, a.host, a.port, a.fps, a.user or None)))


if __name__ == "__main__":
    main()
