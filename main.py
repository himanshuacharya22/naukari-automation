"""main.py — CLI entry point for Naukri job automation."""

from __future__ import annotations

import argparse
import sys

from playwright.sync_api import sync_playwright

from auth import do_login, ensure_session_valid, load_session, save_session
from apply import try_apply
from config import AUTH_STATE_PATH, load_settings
from gemini_client import GeminiClient
from logger import print_log_summary
from search import build_search_url, iter_job_cards
import answer_cache as cache


# ── Sub-commands ─────────────────────────────────────────────────────────────

def cmd_init_session(settings) -> int:
    """
    Open a headed browser, log in, save the session cookie state.
    Must be run at least once before `run`.
    """
    print("=" * 60)
    print("  Naukri Session Initializer")
    print("=" * 60)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=80)
        context = browser.new_context()
        page = context.new_page()
        ok = do_login(page, settings.email, settings.password)
        if not ok:
            print("[main] Login failed. Session not saved.")
            browser.close()
            return 1
        save_session(context)
        print("[main] Session initialised successfully.")
        browser.close()
    return 0


def cmd_run(settings, force_headed: bool) -> int:
    """
    Load a saved session and run the job search + apply loop.
    Auto-initialises the session if none exists yet.
    """
    print("=" * 60)
    print("  Naukri Job Automation")
    print("  Keywords  :", settings.keywords)
    print("  Location  :", settings.location or "(any)")
    print("  Experience:", settings.experience or "(any)")
    print("  Max Apps  :", settings.max_apps)
    print("  Dry Run   :", settings.dry_run)
    print("  Headless  :", settings.headless and not force_headed)
    print("=" * 60)

    # Set up Gemini
    gemini = GeminiClient(settings.gemini_api_key, settings.gemini_model)
    if gemini.is_available:
        print(f"[main] Gemini AI enabled (model: {settings.gemini_model})")
    else:
        print("[main] Gemini AI NOT configured — will use rule-based defaults for form fields.")
        print("       Set GEMINI_API_KEY in your .env to enable smart answering.")

    # Build search URL
    search_url = build_search_url(settings.keywords, settings.location, settings.experience)
    print(f"[main] Search URL: {search_url}\n")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=(settings.headless and not force_headed),
            slow_mo=80,
        )

        # ── Auto session init if no saved session ─────────────────────────
        if not AUTH_STATE_PATH.exists():
            print("[main] No saved session found.")
            raw = input("[main] Start login now to create one? [yes] / no: ").strip().lower()
            if raw in {"", "y", "yes"}:
                print("[main] Launching login flow…")
                init_context = browser.new_context()
                init_page    = init_context.new_page()
                ok = do_login(init_page, settings.email, settings.password)
                if not ok:
                    print("[main] Login failed. Cannot continue.")
                    browser.close()
                    return 1
                save_session(init_context)
                init_context.close()
                print("[main] Session saved. Continuing with job run…\n")
            else:
                print("[main] Skipped. Run `python main.py init-session` manually when ready.")
                browser.close()
                return 1

        try:
            context = load_session(browser)
        except FileNotFoundError as e:
            print(f"[main] {e}")
            browser.close()
            return 1

        # Validate / refresh session
        page  = context.new_page()
        valid = ensure_session_valid(page, settings.email, settings.password)
        if not valid:
            print("[main] Could not establish a valid session. Exiting.")
            browser.close()
            return 1

        # Navigate to search results
        print("[main] Navigating to search page…")
        page.goto(search_url, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)   # 3 s — let results fully render

        # Apply loop — scan up to 200 cards but stop once max_apps are SUCCESSFULLY applied
        applied = 0
        cache.load()   # load answer cache once before starting
        for job_info in iter_job_cards(page, max_cards=200):
            if applied >= settings.max_apps:
                break
            page.wait_for_timeout(1000)   # 2 s pause before each card
            success = try_apply(page, job_info, settings, gemini)
            cache.save()   # persist any new answers learned from this job
            if success:
                applied += 1
                print(f"\n[main] Progress: {applied}/{settings.max_apps} applications.\n")
            page.wait_for_timeout(1000)   # 2 s pause after each attempt
            # Return to search page if we navigated away
            if page.url != search_url and not page.url.startswith(search_url):
                try:
                    page.go_back(wait_until="domcontentloaded", timeout=10_000)
                    page.wait_for_timeout(1000)
                except Exception:
                    page.goto(search_url, wait_until="domcontentloaded")
                    page.wait_for_timeout(1000)

        save_session(context)
        browser.close()

    print(f"\n[main] Done! Applied to {applied} job(s).")
    print_log_summary()
    return 0


def cmd_status() -> int:
    """Print a summary of the application log."""
    print_log_summary()
    return 0


# ── CLI parser ───────────────────────────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="naukri-bot",
        description="Automate Naukri.com job applications with Playwright + Gemini AI.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py init-session          # First-time login (saves browser session)
  python main.py run                   # Run in dry-run mode (default)
  python main.py run --headed          # Force a visible browser window
  python main.py run --no-dry-run      # ACTUALLY submit applications
  python main.py status                # Show application log summary
""",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # init-session
    sub.add_parser("init-session", help="Login and save browser session.")

    # run
    run_cmd = sub.add_parser("run", help="Run the job apply automation.")
    run_cmd.add_argument(
        "--headed",
        action="store_true",
        help="Force a visible browser window (overrides NAUKRI_HEADLESS=true).",
    )
    run_cmd.add_argument(
        "--no-dry-run",
        dest="no_dry_run",
        action="store_true",
        help="Actually submit applications (overrides NAUKRI_DRY_RUN=true).",
    )

    # status
    sub.add_parser("status", help="Print application log summary.")

    return parser.parse_args()


# ── Entry point ──────────────────────────────────────────────────────────────

def main() -> int:
    args = _parse_args()
    settings = load_settings()

    if args.command == "init-session":
        return cmd_init_session(settings)

    if args.command == "run":
        if args.no_dry_run:
            settings.dry_run = False
        return cmd_run(settings, force_headed=args.headed)

    if args.command == "status":
        return cmd_status()

    return 1


if __name__ == "__main__":
    sys.exit(main())
