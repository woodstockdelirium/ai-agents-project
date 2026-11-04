"""The memory store, exposed over MCP. TODO 4 and 5.

    python mcp_server.py            # serves on 8000
    PORT=8001 python mcp_server.py  # a second instance, same store

Targets MCP specification revision 2026-07-28. Every place this file relies
on that revision carries the date in a comment, because the protocol runs a
twelve month deprecation policy and a file without a date is a file nobody
can safely re-check.
"""

from __future__ import annotations

import asyncio
import hmac
import os

from .memory import MemoryStore

try:
    from mcp.server import MCPServer   # revision 2026-07-28. SDK v1 had FastMCP.
except ImportError as exc:             # noqa: BLE001
    raise SystemExit(
        "Could not import MCPServer from mcp.server.\n"
        "The stable v1 line has no MCPServer class, so an unpinned install\n"
        "resolves to something that cannot run this file. Install the pin:\n"
        "    pip install --pre 'mcp==2.0.0rc1'\n"
    ) from exc


app = MCPServer("memory-desk")

from mcp.server.mcpserver import Context   # revision 2026-07-28, SDK 2.0.0rc1


# --------------------------------------------------------------------------
# Who is calling: a bearer token, checked on every request.
# --------------------------------------------------------------------------
#
# Revision 2026-07-28 carries no session, so identity cannot live in the
# transport either: every request has to say who it is, in the HTTP
# Authorization header. The keys come from the environment, never from the
# repository:
#
#   MEMORY_DESK_KEYS="<token>:helpdesk-a,<token>:helpdesk-b"
#
# The caller is read from the request, not from a tool argument, because a
# tool argument is written by the model and a model can be told to write
# anything (week 4's notice board).

def _keys() -> dict[str, str]:
    out = {}
    for pair in os.environ.get("MEMORY_DESK_KEYS", "").split(","):
        token, _, caller = pair.strip().partition(":")
        if token and caller:
            out[token] = caller
    return out


def caller_of(ctx: Context) -> str:
    """The caller id for this request, or raise if there is no valid key."""
    # SDK 2.0.0rc1: the HTTP request the transport attached (a Starlette
    # Request) is request_context.request; stdio has none.
    http_request = getattr(ctx.request_context, "request", None)
    headers = getattr(http_request, "headers", None) or {}
    auth = next((v for k, v in headers.items()
                 if k.lower() == "authorization"), "")
    scheme, _, token = auth.partition(" ")
    if scheme.lower() == "bearer" and token:
        for known, caller in _keys().items():
            if hmac.compare_digest(token, known):   # constant time
                return caller
    raise PermissionError("unauthorized: send a valid "
                          "'Authorization: Bearer <token>' header")


# --------------------------------------------------------------------------
# TODO 4. The memory tools, over the wire.
# --------------------------------------------------------------------------
#
# These are the same three methods you wrote in block 1. What is new is that
# the description is now an interface contract for a model that is not in
# this process, which is the same lesson as week 4's tool schemas one layer
# further out.
#
# The store is loaded per call rather than held in a module global. That
# looks wasteful and it is the point: two server instances share one file, so
# each call reads the current state rather than a copy it cached at startup.
# A server that caches the store in memory is a server with session state
# hiding inside it, whatever the protocol says.

# TODO 4. Wrap the three memory methods as MCP tools.
#
#   remember(subject, kind, fact) -> handle
#   recall(subject, query, k=3)   -> list of facts
#   forget(handle)                -> bool
#
# Two things that are not obvious.
#
# The docstring becomes the tool description that a model in another process
# reads, so it is prompt engineering rather than documentation. Say what the
# tool returns, when NOT to use it, and what an empty result means, exactly
# as in week 4.
#
# Load the store per call rather than holding it in a module global. That
# looks wasteful and it is the point: two instances share one file, so each
# call must read the current state. A server that caches the store at startup
# has session state hiding inside it, whatever the protocol says.


# --------------------------------------------------------------------------
# TODO 5. The handle, which is the week's central move.
# --------------------------------------------------------------------------
#
# open_case mints a name for a piece of ongoing state, and every later call
# takes that name as an ordinary argument.
#
# That is the lecture's claim made executable. The protocol carries no
# session, so the state cannot hide in the transport. It has to be somewhere
# the request can point at, and the request is written by the model, so the
# state becomes something the model can see and reason about.
#
# Compare the two shapes:
#
#   session-based   the server remembers who you are between calls
#   stateless       you say who you are, every time, in the call
#
# The second is more typing and it is the one that scales, because any
# request can land on any instance. 02_stateless.py measures that at the
# wire.


# Revision 2026-07-28: tools are plain functions; the SDK turns the
# signature into the input schema and the docstring into the description.


@app.tool()
def remember(subject: str, kind: str, fact: str, ctx: Context) -> str:
    """Store one fact about one resident and return its handle.

    Use it only for something the resident told you that will matter in a
    later conversation: a bin size, an address, an open request. Do NOT use
    it for the question itself, for anything about another person, or for
    passwords or ID numbers. `subject` is the resident's name exactly as
    used before; `kind` is one word such as "address" or "waste". Returns a
    handle such as fact-1a2b3c4d5e6f7a8b; keep it if the fact may need to be
    deleted later. Facts expire after 90 days.
    """
    return MemoryStore.load().write(subject, kind, fact,
                                    owner=caller_of(ctx))


@app.tool()
def recall(subject: str, query: str, ctx: Context,
           k: int = 3) -> list[str]:
    """Return at most k remembered facts about ONE resident, best first.

    Use it before asking the resident for something they may have told you
    already. Only facts about `subject` are ever searched. Each item reads
    "[date] kind: fact"; if two facts disagree, the newer one comes first
    and is the one to trust. An EMPTY list means nothing matching is
    remembered: ask the resident, and never guess. Keep k at 3 unless you
    need more; every fact costs tokens.
    """
    caller_of(ctx)                     # any authenticated caller
    return MemoryStore.load().search(subject, query, k=max(1, min(k, 10)))


@app.tool()
def forget(handle: str, ctx: Context) -> bool:
    """Permanently delete the fact or case with this handle.

    Use it when a resident asks for something to be deleted, or a fact is
    known to be wrong. It returns true if something was deleted and false if
    the handle did not exist or belongs to another caller. It cannot remove
    what was already said in the current conversation.
    """
    return MemoryStore.load().forget(handle, owner=caller_of(ctx))


# TODO 5. open_case(subject) -> handle, and case_subject(handle) -> subject.
#
# The handle is the state. Later calls pass it as an ordinary argument
# instead of the server remembering who you are.
#
# Write the two tools, then answer this in DECISIONS.md: what would the
# server have had to hold between calls if there were no handle, and what
# would that cost you when a second instance appears behind a load balancer?


@app.tool()
def open_case(subject: str, ctx: Context) -> str:
    """Open a case for one resident and return its handle.

    Revision 2026-07-28 has no session: the server does not remember who
    you are between calls. The returned handle (case- plus random hex) IS
    the state. Pass it to case_subject, and to every later call about this
    case, as an ordinary argument.
    """
    return MemoryStore.load().open_case(subject, owner=caller_of(ctx))


@app.tool()
def case_subject(handle: str, ctx: Context) -> str:
    """Return the resident a case handle belongs to.

    Only the caller that opened the case can read it. Returns an empty
    string if the handle is unknown, expired, closed, or not yours; do not
    guess a resident in that case, open a new case instead.
    """
    return MemoryStore.load().subject_of(handle, owner=caller_of(ctx)) or ""


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"MCP revision 2026-07-28, streamable HTTP, stateless")
    if not _keys():
        print("warning: MEMORY_DESK_KEYS is empty, so every call will be "
              "refused as unauthorized")
    print(f"http://127.0.0.1:{port}/mcp")
    # stateless_http=True is the 2026-07-28 core: no initialize handshake,
    # no Mcp-Session-Id, every request self-describing. Leaving it off puts
    # the server back on the old session-based model, and 02_stateless.py
    # shows you the difference at the wire.
    asyncio.run(app.run_streamable_http_async(
        host="127.0.0.1", port=port, stateless_http=True))
