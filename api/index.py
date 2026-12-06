"""Vercel entry point: every request is routed here (see vercel.json)."""
import json

from app.main import app as fastapi_app


async def app(scope, receive, send):
    # TEMPORARY: report what path Vercel hands us; removed once routing is fixed.
    if scope["type"] == "http" and (b"x-debug-scope", b"1") in scope.get("headers", []):
        info = {k: (v.decode() if isinstance(v, bytes) else v) for k, v in scope.items() if k in ("path", "raw_path", "root_path")}
        body = json.dumps(info).encode()
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": body})
        return
    await fastapi_app(scope, receive, send)
