#!/usr/bin/env python3
"""SGEmu Python — single-process login + game servers."""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.runtime import start_runtime

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("main")


async def main() -> None:
    bin_dir = ROOT / "bin" if (ROOT / "bin").is_dir() else ROOT.parent / "bin"
    runtime = await start_runtime(ROOT / "config.xml", bin_dir)
    try:
        await asyncio.Event().wait()
    except asyncio.CancelledError:
        pass
    finally:
        await runtime.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
