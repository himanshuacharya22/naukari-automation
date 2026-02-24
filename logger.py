"""logger.py — Structured JSONL application logger."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Literal

from config import LOG_PATH

Status = Literal["applied", "skipped", "error", "dry_run"]


def ensure_log_dir() -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)


def log_application(
    *,
    title: str,
    company: str,
    job_id: str,
    url: str,
    status: Status,
    dry_run: bool,
    note: str = "",
) -> None:
    """Append a single application record to the JSONL log file."""
    ensure_log_dir()
    entry = {
        "ts": int(time.time()),
        "title": title,
        "company": company,
        "job_id": job_id,
        "url": url,
        "status": status,
        "dry_run": dry_run,
    }
    if note:
        entry["note"] = note
    with LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def print_log_summary() -> None:
    """Print a summary of all logged applications to stdout."""
    if not LOG_PATH.exists():
        print("No log file found.")
        return
    entries: list[dict] = []
    with LOG_PATH.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    if not entries:
        print("Log file is empty.")
        return

    from collections import Counter
    counts = Counter(e.get("status") for e in entries)
    print(f"\n{'─' * 50}")
    print(f"  Application Log Summary  ({LOG_PATH})")
    print(f"{'─' * 50}")
    for status, count in counts.items():
        print(f"  {status:<12} {count}")
    print(f"{'─' * 50}")
    print(f"  Total entries: {len(entries)}")
    print(f"{'─' * 50}\n")
