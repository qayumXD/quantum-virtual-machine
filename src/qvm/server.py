"""
CLI entry to start the FastAPI server.

Usage:
    python -m qvm.server --host 127.0.0.1 --port 8000
"""

import argparse
import importlib.util

from qvm.exceptions import MissingBackendError


def main():
    try:
        import uvicorn
    except ImportError as exc:
        raise MissingBackendError(
            "FastAPI/uvicorn are required for qvm.server. "
            'Install them with: pip install "quantum-virtual-machine[server]"'
        ) from exc

    if importlib.util.find_spec("api.app") is None:
        raise MissingBackendError(
            "The 'api' server package is not installed on PYTHONPATH. "
            "Run from a repository checkout with PYTHONPATH=.:src uvicorn api.app:app."
        )

    parser = argparse.ArgumentParser(description="Start QVM API server")
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind")
    parser.add_argument("--port", type=int, default=8000, help="Port to bind")
    parser.add_argument("--reload", action="store_true", help="Enable autoreload (dev only)")
    args = parser.parse_args()

    uvicorn.run("api.app:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
