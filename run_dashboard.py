#!/usr/bin/env python3
"""Start the local Social Radar workbench with one command."""

from __future__ import annotations

import argparse
import importlib
from pathlib import Path
import sys
import threading
import webbrowser

def import_uvicorn():
    """Import uvicorn without the collector's selectors.py shadowing stdlib."""
    project_root = Path(__file__).resolve().parent
    original_path = sys.path[:]
    try:
        sys.path[:] = [entry for entry in sys.path if Path(entry or ".").resolve() != project_root]
        return importlib.import_module("uvicorn")
    finally:
        sys.path[:] = original_path


def main() -> None:
    uvicorn = import_uvicorn()
    parser = argparse.ArgumentParser(description="启动本机 RedNote 账号数据分析工作台")
    parser.add_argument("--no-browser", action="store_true", help="不要自动打开默认浏览器")
    parser.add_argument("--port", type=int, default=8789, help="本机监听端口（默认 8789）")
    args = parser.parse_args()
    url = f"http://127.0.0.1:{args.port}/social-radar"
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print(f"Social Radar: {url}")
    uvicorn.run("server.main:app", host="127.0.0.1", port=args.port, reload=False)


if __name__ == "__main__":
    main()
