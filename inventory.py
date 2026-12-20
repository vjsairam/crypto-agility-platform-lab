"""Reconcile approved inventory exports with release observations."""

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path


def index(records):
    result = {}
    if not isinstance(records, list) or not records:
        raise ValueError("An inventory must contain at least one entry")
    for record in records:
        key = record["dns"].lower().rstrip(".")
        if not key or key in result:
            raise ValueError(f"Missing or duplicate identity {key}")
        result[key] = record
    return result


def utc(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timezone required")
    return dt


def reconcile(suppliers, observations, now=None):
    now = now or datetime.now(timezone.utc)
    expected, live = index(suppliers), index(observations)
    findings = []
    for key in sorted(expected.keys() | live.keys()):
        if key not in live:
            findings.append(f"{key}: missing deployment")
            continue
        if key not in expected:
            findings.append(f"{key}: unregistered endpoint")
            continue
        row = live[key]
        for field in ("owner", "supplier", "issuer", "renewal"):
            if not row.get(field) or row[field] != expected[key].get(field):
                findings.append(f"{key}: check {field}")
        for field in ("issued", "served"):
            if not re.fullmatch("[a-f0-9]{64}", row.get(field, "")):
                raise ValueError(f"Invalid leaf fingerprint for {key}")
        if row["issued"] != row["served"]:
            findings.append(f"{key}: stale deployment")
        expires, renewal = utc(row["expires"]), utc(row["renew_at"])
        if renewal >= expires:
            raise ValueError("Invalid renewal schedule")
        if now >= expires:
            findings.append(f"{key}: expired")
        elif now >= renewal:
            findings.append(f"{key}: renewal overdue")
    return findings


def report(history):
    lines = [
        "# Certificate deployment review",
        "",
        "The lab checks a private CA, one synthetic supplier and the live NGINX leaf.",
        "",
        "| Phase | Owner | Revision | Issued SHA-256 | Served SHA-256 | Findings |",
        "|---|---|---:|---|---|---|",
    ]
    for entry in history:
        row = entry["observed"]
        lines.append(
            f"| {entry['phase']} | {row['owner']} | {row['revision']} | "
            f"{row['issued'][:12]} | {row['served'][:12]} | "
            f"{', '.join(entry['findings']) or 'Matched'} |"
        )
    lines.extend(
        [
            "",
            "Hold release until the issued and served fingerprints match. "
            "A successful renewal alone leaves a deployment gap. The rollback test deliberately "
            "reinstates a still-valid previous leaf before restoring the newest revision.",
            "",
            "Fingerprints above are abbreviated. Full values and renewal dates are in history.json.",
            "",
        ]
    )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("suppliers", type=Path)
    parser.add_argument("observations", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    suppliers = json.loads(args.suppliers.read_text())
    rows = json.loads(args.observations.read_text())
    findings = reconcile(suppliers, rows)
    result = {"decision": "hold" if findings else "pass", "findings": findings}
    if args.previous:
        before, after = index(json.loads(args.previous.read_text())), index(rows)
        result["added"] = sorted(after.keys() - before.keys())
        result["removed"] = sorted(before.keys() - after.keys())
        result["changes"] = {
            k: sorted(
                f
                for f in before[k].keys() | after[k].keys()
                if before[k].get(f) != after[k].get(f)
            )
            for k in sorted(before.keys() & after.keys())
            if before[k] != after[k]
        }
    print(json.dumps(result, indent=2))
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
