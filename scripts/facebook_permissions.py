#!/usr/bin/env python3
"""CLI for Facebook page token health diagnosis and safe quarantine.

Read-only by default: scans every facebook_page destination through Meta
Graph /debug_token, classifies ok / missing_scopes / invalid / wrong_page,
and persists health rows. Destinations are only disabled when you pass
--apply-quarantine explicitly. Tokens are never printed.

Examples:
  .venv/bin/python scripts/facebook_permissions.py scan
  .venv/bin/python scripts/facebook_permissions.py scan --json
  .venv/bin/python scripts/facebook_permissions.py scan --apply-quarantine
  .venv/bin/python scripts/facebook_permissions.py list
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def _summary_text(results: list[dict[str, Any]]) -> str:
    from agent.facebook_permissions import summarize_results

    summary = summarize_results(results)
    lines = [
        "scanned={} ok={} missing_scopes={} invalid={}".format(
            summary.get("checked", 0),
            summary.get("ok", 0),
            summary.get("missing_scopes", 0),
            summary.get("invalid", 0),
        )
    ]
    for r in results:
        name = str(r.get("destination_name") or r.get("name") or "?")[:40]
        status = r.get("status") or "?"
        missing = ",".join(r.get("missing_scopes") or [])
        reason = str(r.get("reason") or "")
        lines.append("  - {} [{}] {}{}".format(name, status, missing, (" " + reason[:60]) if reason else ""))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Facebook page token health CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan", help="Diagnose all Facebook page destinations")
    scan.add_argument("--apply-quarantine", action="store_true", help="Disable destinations missing required scopes")
    scan.add_argument("--json", action="store_true", help="Print JSON")
    scan.add_argument("--include-disabled", action="store_true", help="Also scan disabled pages")
    lst = sub.add_parser("list", help="Show persisted health from the local database")
    lst.add_argument("--json", action="store_true", help="Print JSON")
    args = parser.parse_args(argv)

    from agent.facebook_permissions import (
        list_destination_health,
        quarantine_unhealthy_destinations,
        scan_facebook_pages,
    )

    if args.command == "list":
        rows = list_destination_health()
        payload: dict[str, Any] = {"destination_health": rows, "count": len(rows)}
        if args.json:
            _print_json(payload)
        else:
            for r in rows:
                name = str(r.get("destination_name") or r.get("destination_id") or "?")[:40]
                status = r.get("status") or "?"
                missing = ",".join(r.get("missing_scopes") or [])
                print(f"{name} {status} {missing}")
        return 0

    results = scan_facebook_pages(persist=True, include_disabled=args.include_disabled)
    quarantined: list[int] = []
    if args.apply_quarantine:
        quarantined = quarantine_unhealthy_destinations(apply=True)
    payload = {
        "results": [
            {k: v for k, v in r.items() if k != "access_token" and "token" not in k}
            for r in results
        ],
        "quarantined_destination_ids": quarantined,
    }
    if args.json:
        _print_json(payload)
    else:
        print(_summary_text(results))
        if quarantined:
            print(f"Quarantined {len(quarantined)} destination(s): {quarantined}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
