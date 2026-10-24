"""The two week 6 follow-ups, proven: the handle authorization check and
case expiry.

    python 05_handle_auth.py

Starts one MCP server (revision 2026-07-28, stateless) on a throwaway store
with two callers whose keys are generated fresh for this run, so no key is
ever written to the repository. Then tries every way of using a case handle
that is not yours.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = 8951

_spec = importlib.util.spec_from_file_location(
    "client_mod", HERE / "01_mcp_client.py")
_client = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_client)
call, text_of = _client.call, _client.text_of


def outcome(result) -> str:
    if getattr(result, "is_error", False) or getattr(result, "isError", False):
        return f"ERROR {text_of(result)[:70]}"
    return repr(text_of(result))


async def wire_checks(a: str, b: str) -> dict[str, bool]:
    checks = {}
    handle = text_of(await call(PORT, "open_case", token=a,
                                subject="A. Muller"))
    print(f"A opens a case -> {handle}")

    r = await call(PORT, "case_subject", token=a, handle=handle)
    print(f"A reads it      -> {outcome(r)}")
    checks["the owner can read its case"] = text_of(r) == "A. Muller"

    r = await call(PORT, "case_subject", token=b, handle=handle)
    print(f"B reads it      -> {outcome(r)}")
    checks["another caller holding the handle gets nothing"] = \
        text_of(r) == "" and not getattr(r, "is_error", False)

    r = await call(PORT, "case_subject", token="", handle=handle)
    print(f"no token        -> {outcome(r)}")
    checks["no token is refused"] = \
        getattr(r, "is_error", False) and "unauthorized" in text_of(r)

    r = await call(PORT, "case_subject", token=secrets.token_hex(16),
                   handle=handle)
    print(f"a wrong token   -> {outcome(r)}")
    checks["a wrong token is refused"] = \
        getattr(r, "is_error", False) and "unauthorized" in text_of(r)

    r = await call(PORT, "forget", token=b, handle=handle)
    print(f"B forgets it    -> {outcome(r)}")
    still = text_of(await call(PORT, "case_subject", token=a, handle=handle))
    checks["another caller cannot close the case"] = \
        text_of(r).lower() == "false" and still == "A. Muller"

    r = await call(PORT, "forget", token=a, handle=handle)
    gone = text_of(await call(PORT, "case_subject", token=a, handle=handle))
    print(f"A forgets it    -> {outcome(r)}, then reads -> {gone!r}")
    checks["the owner can close the case"] = \
        text_of(r).lower() == "true" and gone == ""
    return checks


def expiry_checks(store_path: Path) -> dict[str, bool]:
    from memory import MemoryStore
    past = (datetime.now(timezone.utc) - timedelta(days=1)) \
        .isoformat(timespec="seconds")
    store_path.write_text(json.dumps({"facts": [], "cases": {
        "case-expired00": {"subject": "C. Old", "owner": "helpdesk-a",
                           "expires_at": past},
        "case-legacy000": "D. Legacy",
    }}), encoding="utf-8")
    store = MemoryStore.load(store_path)
    print(f"\nstore with an expired case and a pre-auth case, after load: "
          f"{sorted(store.cases)}")
    fresh = store.open_case("E. New", owner="helpdesk-a")
    exp = datetime.fromisoformat(store.cases[fresh]["expires_at"])
    days = round((exp - datetime.now(timezone.utc)).total_seconds() / 86400)
    print(f"a new case expires in {days} days")
    return {
        "an expired case is purged on load":
            "case-expired00" not in store.cases,
        "a pre-auth case cannot be read by an authenticated caller":
            store.subject_of("case-legacy000", owner="helpdesk-a") is None,
        "a new case gets a 90-day expiry": days == 90,
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    a, b = secrets.token_hex(16), secrets.token_hex(16)
    tmp = Path(tempfile.mkdtemp(prefix="week06_auth_"))
    env = dict(os.environ, PORT=str(PORT),
               MEMORY_DESK_STORE=str(tmp / "store.json"),
               MEMORY_DESK_KEYS=f"{a}:helpdesk-a,{b}:helpdesk-b")
    server = subprocess.Popen([sys.executable, str(HERE / "mcp_server.py")],
                              env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
    try:
        time.sleep(5)
        checks = asyncio.run(wire_checks(a, b))
    finally:
        server.terminate()
        server.wait(timeout=10)
    checks.update(expiry_checks(tmp / "expiry.json"))
    print()
    for name, passed in checks.items():
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
