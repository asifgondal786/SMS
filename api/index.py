import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

backend_path = str(Path(__file__).resolve().parents[1] / "backend")
if backend_path not in sys.path:
    sys.path.insert(0, backend_path)

from app.main import app as fastapi_app


class VercelPathAdapter:
    def __init__(self, application):
        self.application = application

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            query = scope.get("query_string", b"").decode("utf-8")
            pairs = parse_qsl(query, keep_blank_values=True)
            route = next((value for key, value in pairs if key == "path"), None)
            if route:
                if not route.startswith("/") or route.startswith("//"):
                    route = "/"
                scope = dict(scope)
                scope["path"] = route
                scope["raw_path"] = route.encode("utf-8")
                scope["query_string"] = urlencode(
                    [(key, value) for key, value in pairs if key != "path"]
                ).encode("ascii")
        await self.application(scope, receive, send)


app = VercelPathAdapter(fastapi_app)
