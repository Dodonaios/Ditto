"""Twin API. Phase 0 only exposes a health check; there is no model behind it yet."""

from fastapi import FastAPI

from ditto_schema import SCHEMA_VERSION

from . import __version__

app = FastAPI(title="Ditto twin API", version=__version__)


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "twin",
        "version": __version__,
        "schema_version": SCHEMA_VERSION,
    }
