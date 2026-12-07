#!/usr/bin/env python3
"""Demo app used by the example spec. Not a real service."""

import json
import sys


def main() -> int:
    with open("config.json", encoding="utf-8") as f:
        config = json.load(f)
    print(f"listening on {config['host']}:{config['port']}")
    print(f"connected to {config['host']}:{config['port']}")
    print("2 nodes switched OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
