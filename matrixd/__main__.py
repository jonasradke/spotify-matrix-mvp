import argparse
import asyncio
import getpass
import logging
import os
import sys
from pathlib import Path

from .app import Options, run
from .auth import Auth


def passwd(data_dir: Path, owner: str | None) -> int:
    """Set the web UI password interactively (run over SSH, never via the web)."""
    pw = getpass.getpass("Neues Passwort für die Weboberfläche: ")
    if pw != getpass.getpass("Wiederholen: "):
        print("Die Passwörter stimmen nicht überein.", file=sys.stderr)
        return 1
    auth = Auth(data_dir / "auth.json")
    try:
        auth.set_password(pw)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    if owner and hasattr(os, "chown") and os.geteuid() == 0:
        import pwd

        try:
            u = pwd.getpwnam(owner)
            os.chown(auth.path, u.pw_uid, u.pw_gid)
        except KeyError:
            pass
    os.chmod(auth.path, 0o600)
    print("Passwort gesetzt. Alle bisherigen Anmeldungen sind abgemeldet.")
    return 0


def main() -> None:
    p = argparse.ArgumentParser(prog="matrixd", description="LED matrix display daemon")
    p.add_argument("command", nargs="?", choices=["run", "passwd"], default="run",
                   help="run the daemon (default) or set the web UI password")
    p.add_argument("--emulator", action="store_true", help="no hardware; show the panel in the browser preview")
    p.add_argument("--data-dir", type=Path, default=Path("data"), help="where settings and tokens are stored")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8080, help="plain HTTP port (local only when HTTPS is on)")
    p.add_argument("--https-port", type=int, help="serve HTTPS on this port (needs --cert and --key)")
    p.add_argument("--redirect-port", type=int, help="plain HTTP port that redirects to HTTPS, e.g. 80")
    p.add_argument("--cert", type=Path, help="TLS certificate (PEM)")
    p.add_argument("--key", type=Path, help="TLS private key (PEM)")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--user", default="matrix", help="user to drop root privileges to after matrix init")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args()
    if a.command == "passwd":
        sys.exit(passwd(a.data_dir, a.user or None))
    if a.https_port and not (a.cert and a.key):
        p.error("--https-port needs --cert and --key")
    logging.basicConfig(
        level=logging.DEBUG if a.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(run(Options(a.data_dir, a.emulator, a.host, a.port, a.fps, a.user or None,
                            https_port=a.https_port, redirect_port=a.redirect_port,
                            certfile=a.cert, keyfile=a.key)))


if __name__ == "__main__":
    main()
