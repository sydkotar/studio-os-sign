#!/usr/bin/env python3
"""Guard: no committed release proof is left PENDING.

Every `manifests/*.txt.ots` OpenTimestamps proof starts life as a pending
calendar attestation and must be `ots upgrade`-d once Bitcoin confirms (a few
hours later) so it carries a real `BitcoinBlockHeaderAttestation`. That upgrade
step is easy to lose: a scheduled task can "fire" without actually pulling the
attestation (it did, once — 2026-07-25). This check makes that un-slippable by
failing at "summarize" if any committed proof is still pending well past when
Bitcoin should have confirmed.

Rule: a proof is OVERDUE if `ots info` shows no BitcoinBlockHeaderAttestation
AND the proof was committed more than GRACE_DAYS ago. A freshly-committed proof
that's still confirming (< GRACE_DAYS) is fine and reported as such.

Read-only: never mutates a proof. `ots info` is offline (it reads the local
file's structure — no network, no Bitcoin node needed). If the `ots` client
isn't installed this SKIPS (exit 0) rather than failing, so the check is safe
on a fresh clone.

Exit 0 = OK / nothing overdue / skipped; 1 = a proof is overdue for upgrade.
"""
import datetime
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OTS = Path(os.environ.get("OTS_BIN") or
           (Path.home() / "Library" / "Application Support" / "StudioOS"
            / "ots-venv" / "bin" / "ots"))
GRACE_DAYS = 2  # Bitcoin confirmation is ~hours; 2 days is a generous cushion.


def committed_age_days(path):
    """Days since the proof was last committed (its 'how long has it been
    sitting pending' clock). None if not tracked yet."""
    try:
        out = subprocess.check_output(
            ["git", "-C", str(ROOT), "log", "-1", "--format=%cI", "--", str(path)],
            text=True, stderr=subprocess.DEVNULL).strip()
        if not out:
            return None
        committed = datetime.datetime.fromisoformat(out)
        now = datetime.datetime.now(committed.tzinfo)
        return (now - committed).total_seconds() / 86400.0
    except Exception:
        return None


def main():
    proofs = sorted(ROOT.glob("manifests/*.ots"))
    if not proofs:
        print("release seals: OK (no OpenTimestamps proofs to check)")
        return 0
    if not OTS.exists():
        print(f"release seals: SKIPPED (ots client not found at {OTS}; "
              "set OTS_BIN or install per SETUP.md §8 to enable this guard)")
        return 0

    overdue, confirmed, confirming = [], [], []
    for p in proofs:
        try:
            info = subprocess.check_output(
                [str(OTS), "info", str(p)], text=True,
                stderr=subprocess.STDOUT)
        except Exception as e:
            overdue.append(f"{p.name}: could not read proof ({e})")
            continue
        if "BitcoinBlockHeaderAttestation" in info:
            confirmed.append(p.name)
            continue
        age = committed_age_days(p)
        if age is not None and age > GRACE_DAYS:
            overdue.append(
                f"{p.name}: still PENDING (no Bitcoin attestation) "
                f"{age:.1f} days after commit — run "
                f"`\"{OTS}\" upgrade {p}` then commit the upgraded proof "
                f"(and do the same in studio-os-sign)")
        else:
            confirming.append(p.name)

    if overdue:
        print("RELEASE SEALS OVERDUE:")
        for line in overdue:
            print("  - " + line)
        return 1

    msg = f"release seals: OK ({len(confirmed)} Bitcoin-confirmed"
    if confirming:
        msg += f", {len(confirming)} still confirming (<{GRACE_DAYS}d, fine)"
    msg += ")"
    print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
