"""The door: Streamable HTTP, every request on its own, answers as plain JSON. Protocol versions 2025-03-26 to 2025-11-25
and 2026-07-28, as the MCP library speaks them."""
from __future__ import annotations

import asyncio
import contextlib
import logging

import mcp_types as types
from mcp.server.lowlevel import Server
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import words
from . import elsewhere
from .drafts import open_shelf, open_store
from .meter import Call, open_meter
from .pool import OpenTime, Pool
from .settings import Settings
from .shelf import within
from .spend import Counted, Spend
from .tools import Tools
from .traffic import HEALTH, PATH, Gate

log = logging.getLogger("server")


class OnlyPost:
    """No session, so nothing to listen to and nothing to end: GET and DELETE are told so instead of held open."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].rstrip("/") == PATH and scope["method"] != "POST":
            return await Response(status_code=405, headers={"allow": "POST"})(scope, receive, send)
        await self.app(scope, receive, send)


def make_app(s: Settings, *, pool=None, store=None, meter=None, spend=None):
    """The ASGI application. Store, meter and spend can be handed in; by default the settings choose them."""
    meter = meter or open_meter(s.meter)
    store = store or open_store(s)
    spend = spend or Spend(s, open_shelf(s.store, "spend", s.store_seconds, s.google_key))
    awake = OpenTime()
    pool = pool or Pool(s, on_start=lambda cpu, wall: meter.record(Call("worker_start", "ok", cpu, wall)), clock=awake)
    tools = Tools(s, pool, store, meter, spend)

    async def sweep():
        while True:
            try:
                await within(600, store.purge)
            except Exception:
                log.exception("sweeping out old drafts failed")
            await asyncio.sleep(3600)

    @contextlib.asynccontextmanager
    async def life(_):
        await pool.start()
        beside = [asyncio.create_task(sweep()), asyncio.create_task(spend.keep_up())]
        try:
            yield {}
        finally:
            for t in beside:
                t.cancel()
            await pool.stop()
            await spend.close()

    async def list_tools(ctx, params):
        return types.ListToolsResult(tools=tools.tools)

    async def call_tool(ctx, params):
        if params.name not in tools.takes:
            raise MCPError(types.INVALID_PARAMS, f"There is no tool {params.name[:64]!a}. Tools: {', '.join(tools.takes)}.")
        return await tools.call(params.name, params.arguments or {})

    async def health(request):
        """For the start check of whatever runs the container: 503 until a worker is ready."""
        return JSONResponse({"ok": pool.ready > 0, "workers_ready": pool.ready, "version": words.VERSION}, 200 if pool.ready else 503)

    server = Server(words.NAME, version=words.VERSION, title=words.TITLE,
                    instructions=words.INSTRUCTIONS % {"ops_per_call": s.ops_per_call}, lifespan=life, on_list_tools=list_tools, on_call_tool=call_tool)
    local = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    hosts = [h.strip() for h in s.allowed_hosts.split(",") if h.strip()] or local
    guard = TransportSecuritySettings(
        enable_dns_rebinding_protection="*" not in hosts, allowed_hosts=hosts,
        allowed_origins=[f"{scheme}://{h}" for h in hosts for scheme in ("http", "https")])
    app = server.streamable_http_app(
        streamable_http_path=PATH, json_response=True, stateless_http=True, max_request_body_size=s.request_bytes,
        transport_security=guard, custom_starlette_routes=[Route(HEALTH, health)])
    return Counted(elsewhere.Marked(Gate(OnlyPost(app), s, spend.stopped, opens=spend.opens)), spend, awake)
