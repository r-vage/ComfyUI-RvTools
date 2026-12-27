"""Convert a single document in memory. The browser owns all file handles."""

import asyncio

from aiohttp import web  # type: ignore

from ...core.security.request_security import read_json_object_request, same_origin_browser_request
from ...core.migration_catalog import RVAGED_MARKERS, RVAGED_SUPPORT
from ...core.workflow_migration import CURRENT, DIRECT, LEGACY, SOURCE_SUFFIXES, migrate_workflow


async def sources(request):
    """Keep local preflight and conversion on the same set of serialized IDs."""
    return web.json_response({
        "suffixes": SOURCE_SUFFIXES,
        "markers": RVAGED_MARKERS, "support": RVAGED_SUPPORT,
        "exact": [name for name in DIRECT if not name.endswith(SOURCE_SUFFIXES)],
        "current": sorted(CURRENT.difference(LEGACY)),
    })


async def migrate(request):
    if not same_origin_browser_request(request):
        raise web.HTTPForbidden()
    payload = await read_json_object_request(request, max_bytes=32 * 1024 * 1024)
    try:
        result = await asyncio.to_thread(
            migrate_workflow, payload.get("workflow_json"),
            scan_only=payload.get("scan_only") is True,
        )
    except ValueError:
        # Keep malformed documents out of logs and response messages.
        return web.json_response({"error": "Invalid or unsupported workflow JSON."}, status=400)
    return web.json_response(result, headers={"Cache-Control": "no-store"})
