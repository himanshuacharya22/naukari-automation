"""auth.py — Naukri login and Playwright session management."""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import Browser, BrowserContext, Page

from config import AUTH_STATE_PATH


# ── Session persistence ──────────────────────────────────────────────────────

def save_session(context: BrowserContext) -> None:
    AUTH_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    context.storage_state(path=str(AUTH_STATE_PATH))
    print(f"[auth] Session saved → {AUTH_STATE_PATH}")


def load_session(browser: Browser) -> BrowserContext:
    if not AUTH_STATE_PATH.exists():
        raise FileNotFoundError(
            f"No saved session at '{AUTH_STATE_PATH}'. "
            "Run `python main.py init-session` first."
        )
    return browser.new_context(storage_state=str(AUTH_STATE_PATH))


# ── Login helpers ────────────────────────────────────────────────────────────

def _first_visible(page: Page, selectors: list[str]):
    for sel in selectors:
        loc = page.locator(sel).first
        if loc.count() > 0 and loc.is_visible():
            return loc
    return None


def is_logged_in(page: Page) -> bool:
    """Heuristic check: look for elements present only on logged-in pages."""
    indicators = [
        "a[href*='mnjuser/profile']",
        "div.nI-gNb-drawer",
        "a[href*='logout']",
        "text=Logout",
        ".nI-gNb-info",           # username pill in nav
    ]
    return any(page.locator(sel).count() > 0 for sel in indicators)


def do_login(page: Page, email: str, password: str) -> bool:
    """
    Attempt automatic login. Falls back to manual (for captcha/OTP).
    Returns True if login succeeded.
    """
    print("[auth] Navigating to login page…")
    page.goto("https://www.naukri.com/nlogin/login", wait_until="domcontentloaded")
    page.wait_for_timeout(1000)

    if email and password:
        email_input = _first_visible(
            page,
            [
                "#usernameField",                          # real Naukri login field
                "input[placeholder*='Email']",
                "input[placeholder*='Username']",
                "input[id*='username']",
                "input[id*='email']",
                "input[type='text']",
            ],
        )
        pass_input = _first_visible(
            page,
            [
                "#passwordField",                          # real Naukri login field
                "input[type='password']",
                "input[placeholder*='Password']",
            ],
        )
        submit_btn = _first_visible(
            page,
            [
                "button[type='submit'].blue-btn",          # "Login" (not OTP) button
                "button[type='submit']:has-text('Login')",
                "button[type='submit']",
                "button:has-text('Login')",
                "button:has-text('Sign in')",
            ],
        )
        if email_input and pass_input and submit_btn:
            email_input.fill(email)
            pass_input.fill(password)
            submit_btn.click()
            page.wait_for_timeout(3500)
        else:
            print("[auth] Could not locate login form fields automatically.")

    if is_logged_in(page):
        print("[auth] Login successful (automatic).")
        return True

    # Manual fallback — captcha, OTP, or 2FA.
    print("\n[auth] Automatic login did not complete (captcha / OTP may be required).")
    print("[auth] Please complete the login manually in the browser window.")
    print("[auth] Press ENTER here once you are logged in…")
    input()
    page.wait_for_timeout(1500)
    logged = is_logged_in(page)
    if logged:
        print("[auth] Manual login confirmed.")
    else:
        print("[auth] WARNING: Could not detect a successful login.")
    return logged


def ensure_session_valid(page: Page, email: str, password: str) -> bool:
    """
    Called after loading a saved session. If the session has expired,
    attempts re-login.
    """
    page.goto("https://www.naukri.com/", wait_until="domcontentloaded")
    page.wait_for_timeout(2500)
    if is_logged_in(page):
        print("[auth] Saved session is valid.")
        return True
    print("[auth] Saved session has expired. Attempting re-login…")
    return do_login(page, email, password)
