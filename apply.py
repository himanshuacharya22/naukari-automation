"""apply.py — Apply-button detection, multi-step form handling, and Gemini AI answering."""

from __future__ import annotations

import time
from typing import Optional

from playwright.sync_api import Error, Page

from config import Settings
from gemini_client import GeminiClient
from logger import log_application
import answer_cache as cache


# ── Apply button detection ───────────────────────────────────────────────────

_APPLY_SELECTORS = [
    "button:has-text('Easy Apply')",
    "button:has-text('Apply')",
    "a:has-text('Apply')",
    "#apply-button",
    "[class*='apply-button']",
]

_SKIP_LABELS = {"apply on company site", "external apply", "view on company site"}


def _find_apply_button(page: Page):
    for sel in _APPLY_SELECTORS:
        loc = page.locator(sel).first
        if loc.count() == 0 or not loc.is_visible():
            continue
        label = (loc.inner_text() or "").strip().lower()
        if any(skip in label for skip in _SKIP_LABELS):
            return None  # External applications — skip
        return loc
    return None


# ── Form field extraction ────────────────────────────────────────────────────

# Naukri's global nav/search bar fields that appear on EVERY page and are
# NOT part of the job application form — block them from being filled.
_FIELD_BLOCKLIST = {
    "enter keyword / designation / companies",
    "enter location",
    "select job type",
    "search by company",
    "search jobs",
    "enter skills",
    "keyword",
}


def _is_noise_field(label: str, placeholder: str) -> bool:
    """Return True if this field is part of the Naukri nav/header, not the form."""
    combined = f"{label} {placeholder}".lower().strip()
    return any(blocked in combined for blocked in _FIELD_BLOCKLIST)


def _get_text_inputs(page: Page) -> list[dict]:
    """Return visible text/textarea inputs that look like application questions."""
    fields = []
    for sel in [
        "input[type='text']:visible",
        "input[type='number']:visible",
        "textarea:visible",
        "input[type='tel']:visible",
    ]:
        locs = page.locator(sel)
        for i in range(locs.count()):
            loc = locs.nth(i)
            if not loc.is_visible():
                continue
            # Try to find the nearest label
            label       = _get_label_for(page, loc) or f"Field {i+1}"
            placeholder = (loc.get_attribute("placeholder") or "").strip()
            if _is_noise_field(label, placeholder):
                continue   # skip navbar / search-bar fields
            fields.append({"locator": loc, "label": label, "type": "text"})
    return fields


def _get_select_inputs(page: Page) -> list[dict]:
    """Return visible <select> dropdowns."""
    fields = []
    locs = page.locator("select:visible")
    for i in range(locs.count()):
        loc = locs.nth(i)
        if not loc.is_visible():
            continue
        label = _get_label_for(page, loc) or f"Dropdown {i+1}"
        # Retrieve option texts
        options = loc.locator("option").all_inner_texts()
        options = [o.strip() for o in options if o.strip() and o.strip() != "--"]
        fields.append({"locator": loc, "label": label, "type": "select", "options": options})
    return fields


def _get_radio_groups(page: Page) -> list[dict]:
    """Return radio button groups as single question dicts."""
    processed_names: set[str] = set()
    groups = []
    radios = page.locator("input[type='radio']:visible")
    for i in range(radios.count()):
        r = radios.nth(i)
        name = r.get_attribute("name") or f"radio_{i}"
        if name in processed_names:
            continue
        processed_names.add(name)
        # All radios with this name
        group_locs = page.locator(f"input[type='radio'][name='{name}']")
        options = []
        for j in range(group_locs.count()):
            rl = group_locs.nth(j)
            val = rl.get_attribute("value") or ""
            # Try to find associated label
            rid = rl.get_attribute("id")
            opt_label = ""
            if rid:
                lbl = page.locator(f"label[for='{rid}']")
                if lbl.count() > 0:
                    opt_label = lbl.inner_text().strip()
            options.append({"locator": rl, "label": opt_label or val, "value": val})
        label = _get_label_for(page, group_locs.first) or f"Radio group ({name})"
        groups.append({"type": "radio", "label": label, "options": options, "name": name})
    return groups


def _get_checkboxes(page: Page) -> list[dict]:
    """Return individual checkboxes (yes/no style)."""
    fields = []
    checks = page.locator("input[type='checkbox']:visible")
    for i in range(checks.count()):
        loc = checks.nth(i)
        if not loc.is_visible():
            continue
        label = _get_label_for(page, loc) or f"Checkbox {i+1}"
        fields.append({"locator": loc, "label": label, "type": "checkbox"})
    return fields


def _get_label_for(page: Page, loc) -> str:
    """Attempt to find an associated label for a form element."""
    try:
        el_id = loc.get_attribute("id")
        if el_id:
            lbl = page.locator(f"label[for='{el_id}']")
            if lbl.count() > 0:
                return lbl.first.inner_text().strip()
        # Try aria-label
        aria = loc.get_attribute("aria-label")
        if aria:
            return aria.strip()
        # Try placeholder
        ph = loc.get_attribute("placeholder")
        if ph:
            return ph.strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


# ── Form filler ──────────────────────────────────────────────────────────────

def _fill_text(loc, value: str, dry_run: bool, label: str) -> None:
    if not value:
        return
    if dry_run:
        print(f"  [DRY-RUN] text '{label}' → '{value}'")
        return
    try:
        loc.click()
        loc.fill(value)
    except Error as e:
        print(f"  [apply] Could not fill '{label}': {e}")


def _select_option(loc, value: str, dry_run: bool, label: str) -> None:
    if not value:
        return
    if dry_run:
        print(f"  [DRY-RUN] select '{label}' → '{value}'")
        return
    try:
        loc.select_option(label=value)
    except Error:
        try:
            loc.select_option(value=value)
        except Error as e:
            print(f"  [apply] Could not select '{label}': {e}")


def _click_radio(option: dict, dry_run: bool, group_label: str) -> None:
    if dry_run:
        print(f"  [DRY-RUN] radio '{group_label}' → '{option['label']}'")
        return
    try:
        option["locator"].click()
    except Error as e:
        print(f"  [apply] Could not click radio '{group_label}': {e}")


def _check_checkbox(loc, should_check: bool, dry_run: bool, label: str) -> None:
    if dry_run:
        print(f"  [DRY-RUN] checkbox '{label}' → {'check' if should_check else 'uncheck'}")
        return
    try:
        current = loc.is_checked()
        if current != should_check:
            loc.click()
    except Error as e:
        print(f"  [apply] Could not set checkbox '{label}': {e}")



# ── Chatbot form handler (Naukri's conversational apply) ─────────────────────

# Selectors for the Naukri chatbot apply interface
_CHATBOT_CONTAINER  = ".chatbot_SendMessageContainer, [id*='FooterInputBox'], [id*='InputBox']"
_CHATBOT_BOT_MSG    = ".botMsg span, .botMsg div span, .bot-msg span"
_CHATBOT_INPUT      = "[contenteditable='true'].textArea, [contenteditable='true'][data-placeholder]"
_CHATBOT_SAVE_BTN   = "div.sendMsg, .sendMsgbtn_container div.sendMsg, [id*='sendMsg']"


def _is_chatbot_form(page: Page) -> bool:
    """Return True if the page has Naukri's chatbot apply interface open."""
    return page.locator(_CHATBOT_CONTAINER).count() > 0


def _get_chatbot_question(page: Page) -> str:
    """Extract the latest bot question text from the chatbot."""
    msgs = page.locator(_CHATBOT_BOT_MSG)
    count = msgs.count()
    if count == 0:
        return ""
    # Last bot message is the current question
    return msgs.nth(count - 1).inner_text().strip()


def _chatbot_type_answer(page: Page, answer: str) -> bool:
    """
    Type an answer into Naukri's contenteditable chatbot input.
    Returns True if input was found and filled.
    """
    inp = page.locator(_CHATBOT_INPUT).first
    if inp.count() == 0 or not inp.is_visible():
        return False
    try:
        inp.click()
        # contenteditable doesn't support fill() — use keyboard to clear & type
        inp.press("Control+a")
        inp.press("Delete")
        inp.type(answer, delay=40)   # human-like typing speed
        return True
    except Error as e:
        print(f"  [chatbot] Could not type into input: {e}")
        return False


def _chatbot_click_save(page: Page, dry_run: bool) -> bool:
    """Click the Save/Send button in the chatbot. Returns True if clicked."""
    btn = page.locator(_CHATBOT_SAVE_BTN).first
    if btn.count() == 0 or not btn.is_visible():
        return False
    if dry_run:
        print("  [DRY-RUN] Would click Save in chatbot")
        return True
    try:
        btn.click()
        return True
    except Error as e:
        print(f"  [chatbot] Could not click Save: {e}")
        return False


def handle_chatbot_form(
    page: Page,
    job_info: dict,
    settings: Settings,
    gemini: GeminiClient,
) -> None:
    """
    Handle Naukri's chatbot-style application form.

    Repeatedly:
      1. Read the latest bot question
      2. Generate an answer via Gemini (or smart default)
      3. Type it into the contenteditable input
      4. Click Save
      5. Wait for the next question
    """
    profile  = settings.profile_text()
    jt       = job_info.get("title", "")
    co       = job_info.get("company", "")
    seen_qs: set[str] = set()
    max_iters = 20

    print("\n[chatbot] Detected chatbot apply interface.")

    for _ in range(max_iters):
        question = _get_chatbot_question(page)
        if not question or question in seen_qs:
            print("[chatbot] No new question — chatbot complete.")
            break
        seen_qs.add(question)
        print(f"\n[chatbot] Q: {question}")

        # Check cache first, then call Gemini, then fall back to smart default
        answer = cache.get_or_generate(
            question,
            generator=lambda q=question: gemini.answer_question(
                q, job_title=jt, company=co, profile_text=profile,
            ) if gemini.is_available else "",
            fallback=_smart_default(question, settings) or "N/A",
        )

        print(f"[chatbot] A: {answer}")

        # Type and submit
        if not _chatbot_type_answer(page, answer):
            print("[chatbot] Could not find input — stopping.")
            break

        if not _chatbot_click_save(page, settings.dry_run):
            print("[chatbot] Could not click Save — stopping.")
            break

        if settings.dry_run:
            print("[chatbot] [DRY-RUN] Stopping after first question.")
            break

    print("[chatbot] Chatbot form handling complete.")


# ── Main form handler ────────────────────────────────────────────────────────

def handle_application_form(
    page: Page,
    job_info: dict,
    settings: Settings,
    gemini: GeminiClient,
) -> None:
    """
    Detect and fill all visible form fields using Gemini AI answers.
    Handles multi-step forms by clicking 'Next' / 'Continue' / 'Submit'.
    """
    max_steps = 8
    step = 0

    while step < max_steps:
        step += 1
        print(f"\n[form] === Step {step} ===")
        page.wait_for_timeout(1000)   # 2 s — let form fields render
        _fill_visible_fields(page, job_info, settings, gemini)

        # Look for Next / Continue / Submit
        proceeded = _click_next_or_submit(page, settings)
        if not proceeded:
            print("[form] No Next/Continue/Submit button found — form handling complete.")
            break
        page.wait_for_timeout(1000)   # 2 s — let next step load
        # Check if a success / thank you message appeared
        for conf_text in ["Thank you", "Application submitted", "Successfully applied"]:
            if page.locator(f"text={conf_text}").count() > 0:
                print(f"[form] Detected confirmation: '{conf_text}'")
                return


def _fill_visible_fields(
    page: Page,
    job_info: dict,
    settings: Settings,
    gemini: GeminiClient,
) -> None:
    profile = settings.profile_text()
    jt = job_info.get("title", "")
    co = job_info.get("company", "")

    # ── Text / number / textarea ─────────────────────────────────────────
    for field in _get_text_inputs(page):
        answer = cache.get_or_generate(
            field["label"],
            generator=lambda lbl=field["label"]: gemini.answer_question(
                lbl, job_title=jt, company=co, profile_text=profile,
            ),
            fallback=_smart_default(field["label"], settings),
        )
        _fill_text(field["locator"], answer, settings.dry_run, field["label"])
        print(f"  [form] '{field['label']}' → '{answer}'")

    # ── Dropdowns ────────────────────────────────────────────────────────
    for field in _get_select_inputs(page):
        answer = cache.get_or_generate(
            field["label"],
            generator=lambda lbl=field["label"], opts=field["options"]: gemini.answer_question(
                lbl, options=opts, job_title=jt, company=co, profile_text=profile,
            ),
            fallback=field["options"][0] if field["options"] else "",
        )
        _select_option(field["locator"], answer, settings.dry_run, field["label"])
        print(f"  [form] '{field['label']}' → '{answer}' (dropdown)")

    # ── Radio groups ─────────────────────────────────────────────────────
    for group in _get_radio_groups(page):
        opt_labels = [o["label"] for o in group["options"]]
        answer = cache.get_or_generate(
            group["label"],
            generator=lambda lbl=group["label"], opts=opt_labels: gemini.answer_question(
                lbl, options=opts, job_title=jt, company=co, profile_text=profile,
            ),
            fallback=opt_labels[0] if opt_labels else "",
        )
        chosen = group["options"][0]  # default
        for opt in group["options"]:
            if opt["label"].lower() == answer.lower():
                chosen = opt
                break
        _click_radio(chosen, settings.dry_run, group["label"])
        print(f"  [form] '{group['label']}' → '{chosen['label']}' (radio)")

    # ── Checkboxes ───────────────────────────────────────────────────────
    for field in _get_checkboxes(page):
        answer = cache.get_or_generate(
            field["label"],
            generator=lambda lbl=field["label"]: gemini.answer_question(
                lbl, options=["Yes", "No"], job_title=jt, company=co, profile_text=profile,
            ),
            fallback="Yes",
        )
        should_check = answer.strip().lower() not in {"no", "false", "n", "0"}
        _check_checkbox(field["locator"], should_check, settings.dry_run, field["label"])
        print(f"  [form] '{field['label']}' → {'✔' if should_check else '✘'} (checkbox)")


def _click_next_or_submit(page: Page, settings: Settings) -> bool:
    """Click Next/Continue/Submit if present. Returns True if clicked."""
    button_texts = ["Next", "Continue", "Proceed", "Submit Application", "Submit"]
    for text in button_texts:
        loc = page.locator(f"button:has-text('{text}')").first
        if loc.count() > 0 and loc.is_visible():
            label = loc.inner_text().strip()
            if settings.dry_run:
                print(f"  [DRY-RUN] Would click '{label}'")
                return False  # In dry-run, stop after first step
            loc.click(timeout=6000)
            print(f"  [form] Clicked '{label}'")
            return True
    return False


def _smart_default(label: str, settings: Settings) -> str:
    """Rule-based fallback defaults for common form fields."""
    label_lower = label.lower()
    if "name" in label_lower:
        return settings.candidate_name
    if "email" in label_lower:
        return settings.email
    if "phone" in label_lower or "mobile" in label_lower or "contact" in label_lower:
        return ""  # avoid filling unknown phone numbers
    if "notice" in label_lower:
        return settings.candidate_notice_period
    if "current ctc" in label_lower or "current salary" in label_lower:
        return settings.candidate_current_ctc
    if "expected ctc" in label_lower or "expected salary" in label_lower:
        return settings.candidate_expected_ctc
    if "location" in label_lower or "city" in label_lower:
        return settings.candidate_current_location
    if "experience" in label_lower:
        return settings.candidate_total_experience
    if "skill" in label_lower:
        return settings.candidate_skills
    return ""


# ── Top-level apply orchestrator ─────────────────────────────────────────────

def try_apply(
    page: Page,
    job_info: dict,
    settings: Settings,
    gemini: GeminiClient,
) -> bool:
    """
    Navigate to the job page and attempt to apply.
    Returns True if application was attempted (or dry-run simulated).
    """
    url = job_info.get("url", "")
    title = job_info.get("title", "?")
    company = job_info.get("company", "?")

    if url:
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=20_000)
            page.wait_for_timeout(1000)
        except Error as e:
            print(f"[apply] Could not navigate to job page: {e}")
            log_application(
                title=title, company=company, job_id=job_info.get("job_id", ""),
                url=url, status="error", dry_run=settings.dry_run, note=str(e),
            )
            return False

    apply_btn = _find_apply_button(page)
    if not apply_btn:
        print(f"[apply] No apply button found for '{title}' — skipping.")
        log_application(
            title=title, company=company, job_id=job_info.get("job_id", ""),
            url=url, status="skipped", dry_run=settings.dry_run,
            note="no apply button",
        )
        return False

    btn_text = (apply_btn.inner_text() or "").strip()
    print(f"\n{'─' * 60}")
    print(f"[apply] Job : {title} @ {company}")
    print(f"[apply] URL : {url}")
    print(f"[apply] Button: '{btn_text}'")

    if settings.dry_run:
        print(f"[apply] [DRY-RUN] Would click '{btn_text}'")
        log_application(
            title=title, company=company, job_id=job_info.get("job_id", ""),
            url=url, status="dry_run", dry_run=True,
        )
        return True

    try:
        apply_btn.click(timeout=6000)
        page.wait_for_timeout(1000)
    except Error as e:
        print(f"[apply] Click failed: {e}")
        log_application(
            title=title, company=company, job_id=job_info.get("job_id", ""),
            url=url, status="error", dry_run=settings.dry_run, note=str(e),
        )
        return False

    # Detect which type of form opened (chatbot vs standard HTML form)
    page.wait_for_timeout(2000)
    if _is_chatbot_form(page):
        handle_chatbot_form(page, job_info, settings, gemini)
    else:
        handle_application_form(page, job_info, settings, gemini)

    log_application(
        title=title, company=company, job_id=job_info.get("job_id", ""),
        url=url, status="applied", dry_run=settings.dry_run,
    )
    return True
