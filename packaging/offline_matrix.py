#!/usr/bin/env python3
"""Select only native OCR/Pandoc edition targets requested for a workflow run."""
from __future__ import annotations

import argparse
import json


TARGETS = {
    "x86_64-unknown-linux-gnu": {
        "name": "Linux x64", "runner": "ubuntu-24.04", "runner_arch": "X64", "artifact": "linux-x64",
    },
    "aarch64-unknown-linux-gnu": {
        "name": "Linux ARM64", "runner": "ubuntu-24.04-arm", "runner_arch": "ARM64", "artifact": "linux-arm64",
    },
    "aarch64-apple-darwin": {
        "name": "macOS Apple Silicon", "runner": "macos-15", "runner_arch": "ARM64", "artifact": "macos-arm64", "vcpkg_triplet": "arm64-osx",
    },
    "x86_64-pc-windows-msvc": {
        "name": "Windows x64", "runner": "windows-2025", "runner_arch": "X64", "artifact": "windows-x64", "vcpkg_triplet": "x64-windows-static",
    },
}


def matrix_for_event(event_name: str, requested: str) -> dict[str, list[dict[str, str]]]:
    """Return a complete matrix object without reintroducing unselected include rows."""
    if event_name == "workflow_dispatch" and requested != "all":
        if requested not in TARGETS:
            raise ValueError(f"Unsupported focused target: {requested}")
        selected = [requested]
    else:
        selected = list(TARGETS)
    return {"include": [{"target": target, **TARGETS[target]} for target in selected]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event")
    parser.add_argument("target")
    args = parser.parse_args()
    try:
        print(json.dumps(matrix_for_event(args.event, args.target), separators=(",", ":")))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
