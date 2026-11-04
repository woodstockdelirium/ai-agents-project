"""The memory store, and the handle. TODO 1 to 3.

Two things live here and they are easy to confuse.

**Memory** is what the agent remembers about a resident across runs: facts,
written once and searched later. It is a store.

**A handle** is a name for a piece of state that the agent carries in its own
messages. It is not memory, it is an address. `open_case` mints one, and
every later call passes it back as an ordinary argument.

The distinction is the whole week. Block 2 shows why: when the protocol stops
carrying state for you, the state does not vanish, it becomes an argument
with a name the model can see.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from project.trace import repo_root

# Anchored to the repository, not to whatever directory a script runs from,
# so the MCP server, the client and the tests all open the same file.
# MEMORY_DESK_STORE overrides it, so a test can run a server on a
# throwaway store.
DEFAULT_PATH = Path(os.environ.get(
    "MEMORY_DESK_STORE", repo_root() / "artifacts" / "memory_store.json"))

# Retention: a fact lives 90 days from when it was written, then it is
# purged on the next load. See DECISIONS.md, week 6.
RETENTION_DAYS = 90

_STOP = {"the", "a", "an", "of", "for", "and", "or", "to", "in", "on", "at",
         "is", "are", "my", "i", "what", "which", "how", "do", "does",
         "le", "la", "les", "de", "des", "et", "der", "die", "das", "und"}


def _tokens(text: str) -> set[str]:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return {t for t in re.split(r"[^a-z0-9]+", text)
            if t and t not in _STOP and len(t) > 1}


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Fact:
    subject: str
    kind: str
    text: str
    handle: str
    written_at: str
    expires_at: str = ""      # ISO time; empty only in files written before
    owner: str = ""           # the caller that wrote it; "" before auth


@dataclass
class MemoryStore:
    """A file-backed store. Deliberately not a database and not a vector store.

    Week 7 replaces `search` with real retrieval over embeddings. Keep the
    keyword version behind this one method and next week costs you ten lines
    instead of a refactor.
    """

    path: Path = DEFAULT_PATH
    facts: list[Fact] = field(default_factory=list)
    # handle -> {"subject", "owner", "expires_at"}. A case belongs to the
    # caller that opened it; see subject_of.
    cases: dict[str, dict] = field(default_factory=dict)

    # ----------------------------------------------------------------
    # TODO 1. Writing, and the handle it returns.
    # ----------------------------------------------------------------

    def write(self, subject: str, kind: str, text: str,
              owner: str = "") -> str:
        """TODO 1. Append one fact and return a handle for it.

        Three decisions here, and all three go in DECISIONS.md with a reason.

        What does a handle look like? A sequential `fact-0007` tells anyone
        who sees it how many facts exist and lets them guess `fact-0006`,
        which is a read of somebody else's data. Week 12 attacks exactly
        this.

        What happens when a new fact contradicts an older one? Keeping both
        means `recall` can return two contradictory facts and something has
        to cope. Overwriting means losing what changed and when. Pick one.

        How long does a record live? Nothing here expires, which is a choice
        and the wrong one for a real service holding residents' data. If you
        keep it, say so rather than leaving it unsaid.
        """
        # Handle: 64 random bits. It reveals neither how many facts exist
        # nor any neighbour, so holding one handle gives no way to guess
        # another.
        handle = f"fact-{secrets.token_hex(8)}"
        now = _now()
        # Conflict: keep both. A newer fact never overwrites an older one;
        # search ranks newer first and shows the date, so a contradiction is
        # visible ("moved in March" vs "moved in May") instead of silently
        # lost.
        self.facts.append(Fact(
            subject=subject, kind=kind, text=text, handle=handle,
            written_at=now.isoformat(timespec="seconds"),
            expires_at=(now + timedelta(days=RETENTION_DAYS))
            .isoformat(timespec="seconds"),
            owner=owner))
        self.save()
        return handle

    # ----------------------------------------------------------------
    # TODO 2. Searching, and what k costs.
    # ----------------------------------------------------------------

    def search(self, subject: str, query: str, k: int = 3) -> list[str]:
        """TODO 2. Return at most k remembered facts about ONE subject.

        Scope to the subject BEFORE you score anything. That is not an
        optimization, it is the boundary that stops one resident's memory
        leaking into another's conversation, and it belongs here rather than
        in a sentence asking the model not to do it.

        Keyword overlap is fine. Week 7 replaces the body of this method
        with embeddings and the signature does not change, so keep the
        matching inside this one method.

        Then answer, at the checkpoint: what does k cost you in tokens per
        call, and what happens when the store holds four hundred facts?
        """
        # Week 7: the body is replaced, the signature is not.
        #
        # 1. This resident's own remembered facts come first, scoped to the
        #    subject before anything is scored (the week 6 boundary).
        # 2. The rest of k is filled from the commune corpus by dense
        #    retrieval, with the configuration week 7 chose: nomic-embed-text,
        #    600-character chunks, 80 overlap (DECISIONS.md, week 7).
        #
        # Facts first, because a fact the resident told us outranks a
        # general page about the same topic, and corpus chunks are the same
        # for everybody, so they carry no subject boundary.
        facts = self._facts(subject, query, k)
        if len(facts) >= k:
            return facts[:k]
        from .chunking import load_chunks
        from .retrieval import DenseIndex
        if not hasattr(MemoryStore, "_index"):
            MemoryStore._index = DenseIndex(load_chunks(600, 80),
                                            name="app-s600-o80")
        chunks = MemoryStore._index.search(query, k=k - len(facts))
        return facts + [c.text for c in chunks]

    def _facts(self, subject: str, query: str, k: int) -> list[str]:
        """Week 6's keyword search over one subject's live facts."""
        # 1. The boundary: only this subject's live facts are ever scored.
        now = _now().isoformat(timespec="seconds")
        mine = [f for f in self.facts if f.subject == subject
                and (not f.expires_at or f.expires_at > now)]
        # 2. Keyword overlap (week 7 replaces this body with embeddings).
        q = _tokens(query)
        scored = []
        for position, f in enumerate(mine):
            score = len(q & _tokens(f"{f.kind} {f.text}"))
            if score > 0:
                # Position breaks ties: facts are appended, so later is
                # newer even when two share the same second.
                scored.append((score, f.written_at, position, f))
        # Best overlap first, then newest first.
        scored.sort(key=lambda t: t[:3], reverse=True)
        return [f"[{f.written_at[:10]}] {f.kind}: {f.text}"
                for *_, f in scored[:max(0, k)]]

    # ----------------------------------------------------------------
    # TODO 3. Forgetting, which is not optional.
    # ----------------------------------------------------------------

    def forget(self, handle: str, owner: str | None = None) -> bool:
        """TODO 3. Hard delete by handle. Return whether it existed.

        Not optional. A store that can only be written to is not a store you
        can operate, and "we keep everything forever" is an answer with a
        legal department attached to it.

        One line in DECISIONS.md about what this does NOT reach: anything
        already copied into a running conversation's messages. Deleting the
        fact does not un-say it.
        """
        # With an owner given, only that owner's facts and cases can be
        # deleted; anything else looks exactly like a handle that does not
        # exist, so a stranger learns nothing from trying. owner=None is the
        # trusted local path (operators and tests), with no check.
        def allowed(record_owner: str) -> bool:
            return owner is None or record_owner == owner

        before = len(self.facts)
        self.facts = [f for f in self.facts
                      if not (f.handle == handle and allowed(f.owner))]
        existed = len(self.facts) < before
        case = self.cases.get(handle)
        if case is not None and allowed(case.get("owner", "")):
            del self.cases[handle]
            existed = True
        if existed:
            self.save()
        return existed

    # ----------------------------------------------------------------
    # The handle, which is block 2's subject
    # ----------------------------------------------------------------

    def open_case(self, subject: str, owner: str = "") -> str:
        """Mint an explicit handle for a piece of ongoing state.

        The case records who opened it and expires like a fact does.
        """
        handle = f"case-{secrets.token_hex(6)}"
        now = _now()
        self.cases[handle] = {
            "subject": subject, "owner": owner,
            "expires_at": (now + timedelta(days=RETENTION_DAYS))
            .isoformat(timespec="seconds")}
        self.save()
        return handle

    def subject_of(self, handle: str, owner: str | None = None) -> str | None:
        """The case's subject, or None if unknown, expired, or not owner's.

        The authorization check on the handle: holding a case handle is no
        longer enough, the caller has to be the one that opened it. A case
        that belongs to someone else answers exactly like a case that does
        not exist. owner=None skips the check (trusted local callers only).
        """
        case = self.cases.get(handle)
        if case is None:
            return None
        if case.get("expires_at") and case["expires_at"] <= \
                _now().isoformat(timespec="seconds"):
            return None
        if owner is not None and case.get("owner") != owner:
            return None
        return case.get("subject")

    # ----------------------------------------------------------------
    # Persistence
    # ----------------------------------------------------------------

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({
            "facts": [vars(f) for f in self.facts],
            "cases": self.cases,
        }, indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> "MemoryStore":
        store = cls(path=path)
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            store.facts = [Fact(**f) for f in data.get("facts", [])]
            # Cases written before ownership existed were bare subjects;
            # they get no owner, so an authenticated caller can never claim
            # them.
            store.cases = {h: (c if isinstance(c, dict) else
                               {"subject": c, "owner": "", "expires_at": ""})
                           for h, c in data.get("cases", {}).items()}
            # Retention is enforced on load, for facts and cases alike:
            # expired records are dropped and the file is rewritten.
            now = _now().isoformat(timespec="seconds")
            live = [f for f in store.facts
                    if not f.expires_at or f.expires_at > now]
            live_cases = {h: c for h, c in store.cases.items()
                          if not c.get("expires_at") or c["expires_at"] > now}
            if len(live) != len(store.facts) or \
                    len(live_cases) != len(store.cases):
                store.facts, store.cases = live, live_cases
                store.save()
        return store
