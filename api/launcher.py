"""Packaged entry point that keeps keyboard helpers independent of the API stack."""

from __future__ import annotations

import os
import sys


def main() -> int:
    args = sys.argv[1:]
    if "--mcp" in args:
        import mcp_server

        return mcp_server.main()
    if any(arg in ("--paste", "--enter", "--monitor") for arg in args):
        import windows_input

        return windows_input.main(args)

    import uvicorn

    import main as api

    uvicorn.run(api.app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
