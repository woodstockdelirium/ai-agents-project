"""Checkpoint 1, no model: the store survives a restart, stays inside one
subject, respects k, forgets, and what k and 400 facts cost.

    python 00_memory_checks.py      # run it twice: the second run differs

Uses its own file, artifacts/memory_store_checks.json, so the store the MCP
server uses is not polluted.
"""

from __future__ import annotations

import sys
import time

from memory import MemoryStore
from project.trace import repo_root

PATH = repo_root() / "artifacts" / "memory_store_checks.json"


def approx_tokens(text: str) -> int:
    # Estimate, not a tokenizer: about 4 characters per token for this
    # mostly-English text.
    return max(1, round(len(text) / 4))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    store = MemoryStore.load(PATH)
    muller = [f for f in store.facts if f.subject == "A. Muller"]

    # 1. Restart: the first run writes, the second run finds it.
    if not muller:
        print("run 1: store is empty for A. Muller, writing three facts")
        store.write("A. Muller", "waste", "240 litre bin, collected fortnightly")
        store.write("A. Muller", "address", "12 rue des Jardins, Remerbaach")
        store.write("A. Muller", "address",
                    "moved to 3 rue du Moulin, Remerbaach")  # conflicting write
        store.write("B. Weber", "waste", "120 litre bin, collected weekly")
        print("run it again: the second run should find them")
    else:
        print(f"run 2+: found {len(muller)} facts for A. Muller written by a "
              f"previous process -> the store survived the restart")

    store = MemoryStore.load(PATH)
    print("\nhandles:", [f.handle for f in store.facts][:3], "...")

    # 2. Scope: B. Weber's bin must not come back for A. Muller.
    hits = store.search("A. Muller", "waste bin collected", k=3)
    print("\nsearch A. Muller 'waste bin collected':", hits)
    print("  B. Weber's fact leaked:", any("120 litre" in h for h in hits))

    # 3. Conflict: both addresses kept, newest first.
    print("search A. Muller 'address':",
          store.search("A. Muller", "address Remerbaach", k=3))

    # 4. k, and what it costs per call.
    print("\nk and the tokens it adds to a call (estimate, ~4 chars/token):")
    for k in (1, 3, 5):
        got = store.search("A. Muller", "address waste bin Remerbaach", k=k)
        print(f"  k={k}: {len(got)} facts, ~{approx_tokens(' '.join(got))} "
              f"tokens")

    # 5. Four hundred facts.
    big = MemoryStore(path=repo_root() / "artifacts" / "memory_store_400.json")
    t0 = time.perf_counter()
    for i in range(400):
        big.write(f"resident-{i % 40}", "note",
                  f"note {i}: asked about waste collection bin {i % 7}")
    write_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    for _ in range(100):
        got = big.search("resident-7", "waste collection bin", k=3)
    search_ms = (time.perf_counter() - t0) / 100 * 1000
    size_kb = big.path.stat().st_size / 1024
    print(f"\n400 facts (40 residents x 10): 400 writes took {write_s:.2f}s "
          f"(each write rewrites the whole {size_kb:.0f} KB file), one search "
          f"{search_ms:.2f} ms, returned {len(got)} facts, "
          f"~{approx_tokens(' '.join(got))} tokens")
    big.path.unlink()

    # 6. Forget.
    target = store.facts[0].handle
    print(f"\nforget({target}) -> {store.forget(target)}; "
          f"again -> {store.forget(target)}; "
          f"forget('fact-0006') -> {store.forget('fact-0006')}")
    store.write("A. Muller", "waste", "240 litre bin, collected fortnightly")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
