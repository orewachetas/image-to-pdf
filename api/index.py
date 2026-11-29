import os
import sys
import traceback

# Ensure repository root is on Python module search path
repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

import web_server
from starlette.responses import JSONResponse


class VercelPathAndErrorMiddleware:
    """
    Middleware for Vercel Serverless environment:
    1. Normalizes path so routes match whether Vercel rewrites or strips /api
    2. Catches unhandled exceptions and outputs JSON traces
    """
    def __init__(self, inner_app):
        self.inner_app = inner_app

    async def __call__(self, scope, receive, send):
        if scope.get("type") in ("http", "websocket"):
            path = scope.get("path", "")
            # If path comes in as /api/index.py or /api/index.py/xyz
            if path.startswith("/api/index.py"):
                path = path[len("/api/index.py"):]
                if not path:
                    path = "/"
                elif not path.startswith("/api"):
                    path = "/api" + path
                scope["path"] = path
            # If path comes in without /api prefix (e.g. /load-samples)
            elif path in ("/load-samples", "/upload", "/preview", "/generate-pdf"):
                scope["path"] = "/api" + path

        try:
            await self.inner_app(scope, receive, send)
        except Exception as exc:
            err_trace = traceback.format_exc()
            print("ERROR IN VERCEL SERVERLESS FUNCTION:\n", err_trace, flush=True)
            resp = JSONResponse({
                "error": str(exc),
                "type": type(exc).__name__,
                "trace": err_trace.splitlines()[-6:]
            }, status_code=500)
            await resp(scope, receive, send)


app = VercelPathAndErrorMiddleware(web_server.app)
handler = app
