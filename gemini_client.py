"""gemini_client.py — Gemini AI wrapper for answering application questions."""

from __future__ import annotations

import re
from typing import Optional

try:
    from google import genai
    from google.genai import types as genai_types
    _GENAI_AVAILABLE = True
except ImportError:
    _GENAI_AVAILABLE = False


SYSTEM_INSTRUCTION = """You are an expert job application assistant.
Your job is to answer application form questions on behalf of a candidate, 
based on their profile and the job context provided.

Rules:
- Answer ONLY with the value to fill in — no explanations, no preamble.
- For multiple-choice / dropdown questions, respond with EXACTLY one of the provided options.
- For yes/no questions, respond with exactly "Yes" or "No".
- For numeric fields (CTC, experience), respond with only the number or value, no units unless asked.
- Keep text answers concise and professional (2-3 sentences max for open text).
- If you truly cannot determine the answer, respond with "N/A".
"""


class GeminiClient:
    """Wraps the Gemini generative AI API for form question answering."""

    def __init__(self, api_key: str, model_name: str = "gemini-2.0-flash") -> None:
        self._available = _GENAI_AVAILABLE and bool(api_key)
        self._client = None
        self._model_name = model_name
        if self._available:
            self._client = genai.Client(api_key=api_key)

    @property
    def is_available(self) -> bool:
        return self._available and self._client is not None

    def answer_question(
        self,
        question: str,
        *,
        options: Optional[list[str]] = None,
        job_title: str = "",
        company: str = "",
        profile_text: str = "",
    ) -> str:
        """
        Ask Gemini to answer a single form question.

        Args:
            question:     The label/text of the form field.
            options:      List of allowed choices (for dropdowns / radio).
            job_title:    Title of the job being applied to.
            company:      Company name.
            profile_text: Formatted candidate profile string.

        Returns:
            A plain string answer, or empty string if unavailable.
        """
        if not self.is_available:
            return ""

        prompt = self._build_prompt(question, options, job_title, company, profile_text)
        try:
            response = self._client.models.generate_content(
                model=self._model_name,
                contents=prompt,
                config=genai_types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                ),
            )
            answer = response.text.strip()
            # If options provided, ensure the answer matches one of them exactly.
            if options:
                answer = self._match_option(answer, options)
            return answer
        except Exception as exc:  # noqa: BLE001
            print(f"[Gemini] Error answering '{question}': {exc}")
            return ""

    # ── Private helpers ──────────────────────────────────────────────────────

    def _build_prompt(
        self,
        question: str,
        options: Optional[list[str]],
        job_title: str,
        company: str,
        profile_text: str,
    ) -> str:
        parts: list[str] = []

        if profile_text:
            parts.append(f"## Candidate Profile\n{profile_text}")

        if job_title or company:
            ctx = " at ".join(filter(None, [job_title, company]))
            parts.append(f"## Job Context\nApplying for: {ctx}")

        if options:
            opts_formatted = "\n".join(f"  - {o}" for o in options)
            parts.append(
                f"## Question\n{question}\n\n"
                f"## Available Options\n{opts_formatted}\n\n"
                "Pick EXACTLY one option from the list above."
            )
        else:
            parts.append(f"## Question\n{question}")

        return "\n\n".join(parts)

    @staticmethod
    def _match_option(answer: str, options: list[str]) -> str:
        """Find the best matching option using case-insensitive exact match first,
        then substring match, then return first option as ultimate fallback."""
        answer_lower = answer.lower().strip()
        # Exact match
        for opt in options:
            if opt.lower().strip() == answer_lower:
                return opt
        # Substring match
        for opt in options:
            if answer_lower in opt.lower() or opt.lower() in answer_lower:
                return opt
        # Numeric match (e.g., Gemini says "3", option is "3 Years")
        nums = re.findall(r"\d+", answer_lower)
        if nums:
            for opt in options:
                if any(n in opt for n in nums):
                    return opt
        # Ultimate fallback — first option
        return options[0] if options else answer
