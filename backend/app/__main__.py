"""`python -m app` starts the backend on all interfaces so the phone can reach it over Wi-Fi."""

import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=os.environ.get("ROVA_HOST", "0.0.0.0"),
        port=int(os.environ.get("ROVA_PORT", "8000")),
        reload=os.environ.get("ROVA_RELOAD", "0") == "1",
    )
