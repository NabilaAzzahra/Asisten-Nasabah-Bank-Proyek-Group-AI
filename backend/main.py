"""ASGI entrypoint. `uvicorn main:app` (container) or `python main.py` (local)."""

from __future__ import annotations

from app.api import create_app
from app.config import load_settings

app = create_app(load_settings())


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, proxy_headers=True)
