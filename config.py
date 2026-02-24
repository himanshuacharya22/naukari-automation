"""config.py — Settings loader: Gemini from .env, everything else from interactive prompts + naukri_config.json."""

from __future__ import annotations

import getpass
import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# ── File paths ────────────────────────────────────────────────────────────────

AUTH_STATE_PATH = Path("playwright/.auth/naukri_state.json")
LOG_PATH        = Path("logs/applied_jobs.jsonl")
CONFIG_PATH     = Path("naukri_config.json")   # persisted user config (non-sensitive)


# ── JSON config helpers ───────────────────────────────────────────────────────

def _load_saved_config() -> dict:
    """Load previously saved settings from JSON, or return empty dict on first run."""
    if CONFIG_PATH.exists():
        try:
            with CONFIG_PATH.open("r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _save_config(data: dict) -> None:
    """Persist settings to JSON (password is intentionally excluded)."""
    CONFIG_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n  ✔ Settings saved to {CONFIG_PATH} — they will be your defaults next time.")


# ── Data model ────────────────────────────────────────────────────────────────

@dataclass
class Settings:
    # ── Naukri credentials ──────────────────────────────────────────────────
    email: str
    password: str

    # ── Search parameters ───────────────────────────────────────────────────
    keywords: str
    location: str
    experience: str          # e.g. "3" (years) passed as query param
    max_apps: int

    # ── Runtime flags ───────────────────────────────────────────────────────
    headless: bool
    dry_run: bool

    # ── Gemini (from .env only) ──────────────────────────────────────────────
    gemini_api_key: str
    gemini_model: str

    # ── Candidate profile (fed to Gemini for smarter answers) ───────────────
    candidate_name: str
    candidate_skills: str           # comma-separated
    candidate_notice_period: str    # e.g. "30 days"
    candidate_current_ctc: str      # e.g. "8 LPA"
    candidate_expected_ctc: str     # e.g. "12 LPA"
    candidate_current_location: str
    candidate_total_experience: str # e.g. "3 years"
    candidate_summary: str          # brief bio for open-ended questions

    def profile_text(self) -> str:
        """Return a compact profile string for inclusion in Gemini prompts."""
        lines = [
            f"Name: {self.candidate_name}",
            f"Total Experience: {self.candidate_total_experience}",
            f"Skills: {self.candidate_skills}",
            f"Current Location: {self.candidate_current_location}",
            f"Notice Period: {self.candidate_notice_period}",
            f"Current CTC: {self.candidate_current_ctc}",
            f"Expected CTC: {self.candidate_expected_ctc}",
        ]
        if self.candidate_summary:
            lines.append(f"Summary: {self.candidate_summary}")
        return "\n".join(lines)


# ── Interactive prompt helpers ────────────────────────────────────────────────

def _prompt(label: str, default: str = "", required: bool = False) -> str:
    """Show an interactive prompt. Press Enter to accept the shown default."""
    hint = f" [{default}]" if default else ""
    while True:
        value = input(f"  {label}{hint}: ").strip()
        if not value:
            value = default
        if required and not value:
            print(f"  ⚠  '{label}' is required — please enter a value.")
            continue
        return value


def _prompt_secret(label: str) -> str:
    """Prompt for a secret value (hidden input). Never stored to disk."""
    return getpass.getpass(f"  {label}: ").strip()


def _prompt_int(label: str, default: int) -> int:
    while True:
        raw = _prompt(label, str(default))
        try:
            return int(raw)
        except ValueError:
            print("  ⚠  Please enter a whole number.")


def _prompt_bool(label: str, default: bool) -> bool:
    default_str = "yes" if default else "no"
    raw = _prompt(f"{label} (yes/no)", default=default_str).lower()
    return raw in {"1", "true", "yes", "y", "on"}


def _section(title: str) -> None:
    print(f"\n{'─' * 55}")
    print(f"  {title}")
    print(f"{'─' * 55}")


# ── Main settings loader ──────────────────────────────────────────────────────

def load_settings() -> Settings:
    """
    Collect all settings interactively.

    On repeat runs (naukri_config.json exists), asks "Use all saved settings?"
    first — if yes, skips every prompt and only asks for the password.

    Gemini credentials are loaded silently from .env only and never prompted.
    Password is always prompted (never saved to disk).
    """
    load_dotenv()  # only for GEMINI_API_KEY and GEMINI_MODEL

    saved       = _load_saved_config()
    has_saved   = bool(saved)

    print("\n" + "═" * 55)
    print("  Naukri Automation — Configuration")
    print("═" * 55)

    # ── Quick-accept shortcut (skip all questions except password) ────────
    use_saved = False
    if has_saved:
        print(f"\n  Saved profile: {saved.get('email', '')}  |  "
              f"{saved.get('keywords', '')}  |  {saved.get('location', '') or 'any location'}")
        raw = input("  Use all saved settings? [yes] / no to edit: ").strip().lower()
        use_saved = raw in {"", "y", "yes"}

    if use_saved:
        # Only ask for password — never stored
        print()
        password = _prompt_secret("Password (not saved)")
        if not password:
            print("  ⚠  No password entered — you may need to log in manually.")

        gemini_key   = os.getenv("GEMINI_API_KEY", "").strip()
        gemini_model = os.getenv("GEMINI_MODEL", "gemini-1.5-flash").strip()

        print(f"\n  ✔ Using saved settings from {CONFIG_PATH}\n")
        return Settings(
            email                    = saved["email"],
            password                 = password,
            keywords                 = saved.get("keywords", "python developer"),
            location                 = saved.get("location", ""),
            experience               = saved.get("experience", ""),
            max_apps                 = saved.get("max_apps", 10),
            headless                 = saved.get("headless", False),
            dry_run                  = saved.get("dry_run", True),
            gemini_api_key           = gemini_key,
            gemini_model             = gemini_model,
            candidate_name           = saved.get("candidate_name", ""),
            candidate_skills         = saved.get("candidate_skills", ""),
            candidate_notice_period  = saved.get("candidate_notice_period", "Immediate"),
            candidate_current_ctc    = saved.get("candidate_current_ctc", ""),
            candidate_expected_ctc   = saved.get("candidate_expected_ctc", ""),
            candidate_current_location = saved.get("candidate_current_location", ""),
            candidate_total_experience = saved.get("candidate_total_experience", ""),
            candidate_summary        = saved.get("candidate_summary", ""),
        )

    # ── Full interactive flow (first run or user chose to edit) ───────────
    if not has_saved:
        print("  First run! Fill in your details below.")
    else:
        print("  Press Enter to accept your saved defaults in [brackets].")

    # ── Naukri credentials ────────────────────────────────────────────────
    _section("① Naukri Account")
    email    = _prompt("Email", default=saved.get("email", ""), required=True)
    password = _prompt_secret("Password (not saved)")
    if not password:
        print("  ⚠  No password entered — you may need to log in manually.")

    # ── Search parameters ─────────────────────────────────────────────────
    _section("② Job Search")
    keywords   = _prompt(
        "Keywords (e.g. python developer)",
        default=saved.get("keywords", "python developer"),
        required=True,
    )
    location   = _prompt(
        "Location  (e.g. Bengaluru, leave blank for all)",
        default=saved.get("location", ""),
    )
    experience = _prompt(
        "Experience in years (e.g. 3, leave blank for all)",
        default=saved.get("experience", ""),
    )
    max_apps   = _prompt_int(
        "Max applications per run",
        default=saved.get("max_apps", 10),
    )

    # ── Runtime flags ─────────────────────────────────────────────────────
    _section("③ Runtime Flags")
    headless = _prompt_bool(
        "Run browser in background (headless)?",
        default=saved.get("headless", False),
    )
    dry_run = _prompt_bool(
        "Dry-run mode? (simulate without submitting)",
        default=saved.get("dry_run", True),
    )

    # ── Candidate profile ─────────────────────────────────────────────────
    _section("④ Candidate Profile  (used by Gemini to answer form questions)")
    candidate_name      = _prompt("Full name",
                                  default=saved.get("candidate_name", ""))
    candidate_skills    = _prompt("Skills (comma-separated)",
                                  default=saved.get("candidate_skills", ""))
    candidate_total_exp = _prompt("Total experience (e.g. 3 years)",
                                  default=saved.get("candidate_total_experience", ""))
    candidate_notice    = _prompt("Notice period (e.g. 30 days / Immediate)",
                                  default=saved.get("candidate_notice_period", "Immediate"))
    candidate_curr_ctc  = _prompt("Current CTC (e.g. 8 LPA)",
                                  default=saved.get("candidate_current_ctc", ""))
    candidate_exp_ctc   = _prompt("Expected CTC (e.g. 12 LPA)",
                                  default=saved.get("candidate_expected_ctc", ""))
    candidate_location  = _prompt("Current location (city)",
                                  default=saved.get("candidate_current_location", ""))
    candidate_summary   = _prompt("Brief bio / summary (for open-ended questions)",
                                  default=saved.get("candidate_summary", ""))

    # ── Gemini (from .env silently — not prompted) ────────────────────────
    gemini_key   = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-1.5-flash").strip()

    # ── Persist non-sensitive values to JSON ──────────────────────────────
    _save_config({
        "email":                      email,
        "keywords":                   keywords,
        "location":                   location,
        "experience":                 experience,
        "max_apps":                   max_apps,
        "headless":                   headless,
        "dry_run":                    dry_run,
        "candidate_name":             candidate_name,
        "candidate_skills":           candidate_skills,
        "candidate_total_experience": candidate_total_exp,
        "candidate_notice_period":    candidate_notice,
        "candidate_current_ctc":      candidate_curr_ctc,
        "candidate_expected_ctc":     candidate_exp_ctc,
        "candidate_current_location": candidate_location,
        "candidate_summary":          candidate_summary,
    })

    print()
    return Settings(
        email                    = email,
        password                 = password,
        keywords                 = keywords,
        location                 = location,
        experience               = experience,
        max_apps                 = max_apps,
        headless                 = headless,
        dry_run                  = dry_run,
        gemini_api_key           = gemini_key,
        gemini_model             = gemini_model,
        candidate_name           = candidate_name,
        candidate_skills         = candidate_skills,
        candidate_notice_period  = candidate_notice,
        candidate_current_ctc    = candidate_curr_ctc,
        candidate_expected_ctc   = candidate_exp_ctc,
        candidate_current_location = candidate_location,
        candidate_total_experience = candidate_total_exp,
        candidate_summary        = candidate_summary,
    )
