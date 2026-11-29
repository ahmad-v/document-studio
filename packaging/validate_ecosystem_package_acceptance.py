#!/usr/bin/env python3
"""Validate requirement coverage and evidence dependencies in the 60-package matrix."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

STUDIOS = ("file-studio", "data-studio", "document-studio", "speech-studio")
TARGET_FORMATS = {
    "windows-x64": ("exe", "msi", "portable-zip"),
    "windows-arm64": ("exe", "msi", "portable-zip"),
    "linux-x64": ("deb", "rpm", "appimage", "flatpak"),
    "linux-arm64": ("deb", "rpm", "appimage", "flatpak"),
    "macos-arm64": ("dmg",),
}
STAGES = (
    "package_build",
    "architecture",
    "install_or_extract",
    "application_launch",
    "native_dependencies",
    "private_engines",
    "model_assets",
    "offline_operation",
    "settings_persistence",
    "desktop_integration",
    "upgrade",
    "uninstall",
    "user_data_preservation",
    "third_party_notices",
    "integrity",
)
REQUIRED_COLUMNS = (
    "studio",
    "target",
    "format",
    *STAGES,
    "compressed_bytes",
    "installed_bytes",
    "evidence",
    "limitations",
)
NOT_RUN = "not-run"


def validate(path: Path) -> list[str]:
    errors: list[str] = []
    try:
        with path.open(newline="", encoding="utf-8-sig") as source:
            reader = csv.DictReader(source)
            if reader.fieldnames != list(REQUIRED_COLUMNS):
                return ["header does not match the v1.3 acceptance schema"]
            rows = list(reader)
    except (OSError, csv.Error, UnicodeError) as error:
        return [f"cannot read acceptance matrix: {error}"]

    expected = {
        (studio, target, package_format)
        for studio in STUDIOS
        for target, formats in TARGET_FORMATS.items()
        for package_format in formats
    }
    seen: set[tuple[str, str, str]] = set()
    for line, row in enumerate(rows, start=2):
        key = (row["studio"], row["target"], row["format"])
        if key not in expected:
            errors.append(f"line {line}: unexpected package combination {key!r}")
        if key in seen:
            errors.append(f"line {line}: duplicate package combination {key!r}")
        seen.add(key)

        statuses = {stage: row[stage].strip() for stage in STAGES}
        passed = {
            stage for stage, status in statuses.items() if status.startswith("passed")
        }
        for stage, status in statuses.items():
            if not status:
                errors.append(f"line {line}: {stage} is empty; use not-run or evidence")
            elif status != NOT_RUN and not status.startswith(
                ("passed", "blocked", "not-applicable", "not included")
            ):
                errors.append(f"line {line}: unrecognized status for {stage}: {status!r}")

        dependencies = {
            "architecture": "package_build",
            "install_or_extract": "package_build",
            "application_launch": "install_or_extract",
            "native_dependencies": "install_or_extract",
            "private_engines": "install_or_extract",
            "model_assets": "install_or_extract",
            "offline_operation": "application_launch",
            "settings_persistence": "application_launch",
            "desktop_integration": "install_or_extract",
            "upgrade": "install_or_extract",
            "uninstall": "install_or_extract",
            "user_data_preservation": "uninstall",
            "third_party_notices": "package_build",
            "integrity": "package_build",
        }
        for stage, prerequisite in dependencies.items():
            if stage in passed and prerequisite not in passed:
                errors.append(
                    f"line {line}: {stage} is passed but prerequisite {prerequisite} is not"
                )

        if passed and not row["evidence"].strip():
            errors.append(f"line {line}: passed stages require an evidence reference")
        for size_column in ("compressed_bytes", "installed_bytes"):
            value = row[size_column].strip()
            if value and value != NOT_RUN:
                try:
                    if int(value) <= 0:
                        raise ValueError
                except ValueError:
                    errors.append(f"line {line}: {size_column} must be a positive byte count")
        if "package_build" in passed and row["compressed_bytes"].strip() == NOT_RUN:
            errors.append(f"line {line}: a built package requires its compressed byte size")

    missing = expected - seen
    for studio, target, package_format in sorted(missing):
        errors.append(f"missing required package combination: {studio}/{target}/{package_format}")
    if len(rows) != len(expected):
        errors.append(f"matrix has {len(rows)} rows; expected {len(expected)}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "matrix",
        nargs="?",
        type=Path,
        default=Path(__file__).with_name("ECOSYSTEM_PACKAGE_ACCEPTANCE.csv"),
    )
    args = parser.parse_args()
    errors = validate(args.matrix)
    if errors:
        print("Package acceptance matrix is invalid:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    print(f"Validated all {len(STUDIOS) * sum(map(len, TARGET_FORMATS.values()))} required package combinations.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
