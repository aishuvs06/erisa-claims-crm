from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from .config import ROOT
from .db import get_db
from .logs import log_requests, set_up_logging
from .routers import auth, claims, dashboard, imports

DIST = ROOT / "frontend" / "dist"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}

set_up_logging()
app = FastAPI(title="Claims CRM", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protect(request: Request, call_next):
    # Browsers won't let another site add this header, so a request with it is ours.
    # Together with the SameSite=Strict cookie this stops cross-site requests.
    if (
        request.url.path.startswith("/api/")
        and request.method not in SAFE_METHODS
        and request.headers.get("x-requested-with") != "claims-crm"
    ):
        return JSONResponse({"detail": "This request did not come from the app."}, 403)
    response = await call_next(request)
    response.headers.update(SECURITY_HEADERS)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.middleware("http")(log_requests)

for module in (auth, claims, imports, dashboard):
    app.include_router(module.router)


@app.get("/healthz", tags=["health"])
def health(db: Session = Depends(get_db)):
    db.execute(text("select 1"))
    return {"status": "ok"}


@app.api_route("/api/{path:path}", methods=["GET", "POST"], include_in_schema=False)
def unknown_api(path: str):
    return JSONResponse({"detail": "Not found."}, 404)


if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        """Every other address is a page in the React app."""
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
