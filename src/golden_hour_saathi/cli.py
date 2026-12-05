from __future__ import annotations

import os

import uvicorn


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    host = os.environ.get("HOST", "0.0.0.0")
    print(f"Starting Golden Hour Saathi on http://127.0.0.1:{port} (binding {host}:{port})")
    uvicorn.run("golden_hour_saathi.api.main:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
