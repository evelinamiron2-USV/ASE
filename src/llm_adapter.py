"""
ADR-0001: Unified LLM Adapter with Gemini (Primary) -> Mistral (Fallback),
Exponential Backoff + Jitter, and independent Circuit Breakers.
"""
import logging
import os
import random
import sys
import time
from dataclasses import dataclass
from typing import Optional

import requests

logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
log = logging.getLogger("llm-adapter")

MAX_ATTEMPTS = 3
BASE_DELAY_S = 0.8
MAX_DELAY_S = 6.0
TIMEOUT_S = 25
CB_THRESHOLD = 3
CB_COOLDOWN_S = 60
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class LLMUnavailable(Exception):
    """Raised when both primary (Gemini) and fallback (Mistral) providers fail."""


@dataclass
class LLMResponse:
    text: str
    provider: str
    degraded: bool = False


class CircuitBreaker:
    def __init__(self, name: str, threshold: int = CB_THRESHOLD, cooldown_s: float = CB_COOLDOWN_S):
        self.name = name
        self.threshold = threshold
        self.cooldown_s = cooldown_s
        self.failures = 0
        self.opened_at: Optional[float] = None

    def allow(self) -> bool:
        if self.opened_at is None:
            return True
        if time.monotonic() - self.opened_at >= self.cooldown_s:
            log.info("Circuit %s entering HALF-OPEN state", self.name)
            return True
        return False

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = time.monotonic()
            log.warning("Circuit %s OPENED for %ss after %d failures", self.name, self.cooldown_s, self.failures)


class LLMAdapter:
    def __init__(self):
        self.breakers = {
            "gemini": CircuitBreaker("gemini"),
            "mistral": CircuitBreaker("mistral"),
        }
        self._fake_failures_left = int(os.environ.get("FAKE_LLM_FAILURES", "0"))

    def _call_fake(self, prompt: str) -> str:
        if self._fake_failures_left > 0:
            self._fake_failures_left -= 1
            raise requests.HTTPError("Simulated 429 Rate Limit", response=type("R", (), {"status_code": 429, "headers": {}})())
        return (
            "[Simulated Verified Response] Based strictly on the official leaflet sections retrieved: "
            "Follow the prescribed timing, take with food where indicated, and never exceed the maximum daily dose. "
            "(Teaching prototype - not medical advice.)"
        )

    def _call_gemini(self, prompt: str, system_instruction: str) -> str:
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ValueError("GEMINI_API_KEY not configured")
        model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 600},
        }
        resp = requests.post(url, headers={"x-goog-api-key": api_key}, json=payload, timeout=TIMEOUT_S)
        if resp.status_code != 200:
            err = requests.HTTPError(f"Gemini HTTP {resp.status_code}")
            err.response = resp
            raise err
        data = resp.json()
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()

    def _call_mistral(self, prompt: str, system_instruction: str) -> str:
        api_key = os.environ.get("MISTRAL_API_KEY", "").strip()
        if not api_key:
            raise ValueError("MISTRAL_API_KEY not configured")
        model = os.environ.get("MISTRAL_MODEL", "mistral-small-latest")
        url = "https://api.mistral.ai/v1/chat/completions"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "max_tokens": 600,
        }
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=TIMEOUT_S,
        )
        if resp.status_code != 200:
            err = requests.HTTPError(f"Mistral HTTP {resp.status_code}")
            err.response = resp
            raise err
        data = resp.json()
        return data["choices"][0]["message"]["content"].strip()

    def _try_provider(self, provider: str, prompt: str, system_instruction: str) -> Optional[str]:
        cb = self.breakers[provider]
        if not cb.allow():
            log.info("Skipping %s (circuit OPEN)", provider)
            return None

        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                if os.environ.get("LLM_PROVIDER") == "fake":
                    text = self._call_fake(prompt)
                elif provider == "gemini":
                    text = self._call_gemini(prompt, system_instruction)
                else:
                    text = self._call_mistral(prompt, system_instruction)
                cb.record_success()
                return text
            except ValueError as cfg_err:
                log.info("Provider %s skipped: %s", provider, cfg_err)
                return None
            except requests.HTTPError as http_err:
                status = getattr(http_err.response, "status_code", None)
                log.warning("%s attempt %d/%d failed with HTTP %s", provider, attempt, MAX_ATTEMPTS, status)
                if status not in RETRYABLE_STATUS:
                    break
            except requests.RequestException as net_err:
                log.warning("%s attempt %d/%d network error: %s", provider, attempt, MAX_ATTEMPTS, type(net_err).__name__)

            if attempt < MAX_ATTEMPTS:
                delay = min(MAX_DELAY_S, BASE_DELAY_S * (2 ** (attempt - 1))) + random.uniform(0, 0.3)
                time.sleep(delay)

        cb.record_failure()
        return None

    def generate(self, prompt: str, system_instruction: str = "") -> LLMResponse:
        # 1. Try Primary: Gemini
        gemini_out = self._try_provider("gemini", prompt, system_instruction)
        if gemini_out:
            return LLMResponse(text=gemini_out, provider="gemini", degraded=False)

        # 2. Try Fallback: Mistral
        log.info("Falling back to Mistral provider...")
        mistral_out = self._try_provider("mistral", prompt, system_instruction)
        if mistral_out:
            return LLMResponse(text=mistral_out, provider="mistral-fallback", degraded=True)

        raise LLMUnavailable("Both Gemini and Mistral providers are unavailable.")