"""Provider failover for OpenAI-compatible chat-completion APIs."""

import hashlib
import json
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    OpenAI,
)
from openai.types.chat import ChatCompletion
from pydantic import ValidationError

from medplain.paths import code_root

GEMINI_CACHE_DIR = code_root() / ".cache" / "gemini"
_COMPLETION_TIMEOUT = httpx.Timeout(
    connect=20.0,
    read=60.0,
    write=60.0,
    pool=20.0,
)
_TRANSLATION_TIMEOUT = httpx.Timeout(
    connect=20.0,
    read=25.0,
    write=60.0,
    pool=20.0,
)
_RETRY_BACKOFF_SECONDS = (2, 5, 15, 30, 60)
_IMMEDIATE_FAILOVER_STATUSES = {400, 401, 404}


@dataclass(frozen=True)
class Provider:
    name: str
    api_keys: tuple[str, ...]
    base_url: str
    model: str
    translation_model: str


@dataclass(frozen=True)
class ModelAttempt:
    provider: str
    model: str
    key_index: int

    @property
    def label(self) -> str:
        display_model = self.model
        prefix = f"{self.provider}-"
        if display_model.casefold().startswith(prefix):
            display_model = display_model[len(prefix) :]
        return f"{self.provider} {display_model} key {self.key_index}"


@dataclass
class ApiKeyState:
    cooldown_until: float = 0.0
    consecutive_429s: int = 0
    dropped: bool = False


class ModelUnavailableError(RuntimeError):
    """All configured provider attempts failed."""

    def __init__(self, failures: list[str]) -> None:
        self.failures = tuple(failures)
        details = "\n".join(f"- {failure}" for failure in failures)
        super().__init__(f"All configured model attempts failed:\n{details}")


def _gemini_cache_path(model_name: str, request: dict[str, Any]) -> Path:
    payload = {"model": model_name, **request}
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    ).encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    return GEMINI_CACHE_DIR / f"{digest}.json"


def _read_gemini_cache(path: Path) -> ChatCompletion | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return ChatCompletion.model_validate(payload)
    except (OSError, json.JSONDecodeError, TypeError, ValidationError):
        return None


def _write_gemini_cache(path: Path, response: Any) -> None:
    if not isinstance(response, ChatCompletion):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(response.model_dump_json(), encoding="utf-8")


def _retry_after_seconds(error: APIStatusError) -> float:
    retry_after = error.response.headers.get("retry-after")
    if retry_after is None:
        return 60.0
    try:
        return max(0.0, float(retry_after))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(retry_after)
        except (TypeError, ValueError, OverflowError):
            return 60.0
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())


def _comma_separated_keys(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    return tuple(key.strip() for key in value.split(",") if key.strip())


def _providers_from_env() -> tuple[Provider, ...]:
    provider_order = tuple(
        dict.fromkeys(
            provider.strip().casefold()
            for provider in os.getenv("LLM_PROVIDER_ORDER", "gemini,groq").split(",")
            if provider.strip()
        )
    )
    if not provider_order:
        raise ValueError("LLM_PROVIDER_ORDER must contain at least one provider.")
    unknown = [provider for provider in provider_order if provider not in {"gemini", "groq"}]
    if unknown:
        raise ValueError(f"Unknown LLM provider(s): {', '.join(unknown)}")

    provider_settings = {
        "gemini": (
            tuple(
                dict.fromkeys(
                    _comma_separated_keys(os.getenv("GEMINI_API_KEY"))
                    + _comma_separated_keys(os.getenv("GEMINI_API_KEYS"))
                )
            ),
            os.getenv(
                "GEMINI_BASE_URL",
                "https://generativelanguage.googleapis.com/v1beta/openai/",
            ),
            os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
            os.getenv("GEMINI_TRANSLATE_MODEL", "gemini-3.5-flash-lite"),
        ),
        "groq": (
            _comma_separated_keys(os.getenv("GROQ_API_KEY")),
            os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
            os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            os.getenv("GROQ_TRANSLATE_MODEL", "openai/gpt-oss-20b"),
        ),
    }
    return tuple(Provider(name, *provider_settings[name]) for name in provider_order)


class CompletionRouter:
    """Expose the OpenAI chat-completions interface with ordered key failover."""

    def __init__(self, providers: tuple[Provider, ...]) -> None:
        self.providers = providers
        self.last_attempt: ModelAttempt | None = None
        self.gemini_cache_hits = 0
        self.gemini_cache_misses = 0
        self.key_states = {
            (provider.name, key_index): ApiKeyState()
            for provider in providers
            for key_index in range(1, len(provider.api_keys) + 1)
        }
        self._next_key_indices = {provider.name: 0 for provider in providers}
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def _next_available_key(self, provider: Provider) -> int | None:
        key_count = len(provider.api_keys)
        while True:
            now = time.monotonic()
            start_index = self._next_key_indices[provider.name]
            active: list[tuple[int, ApiKeyState]] = []
            available: list[tuple[int, ApiKeyState]] = []
            for offset in range(key_count):
                key_index = (start_index + offset) % key_count + 1
                state = self.key_states[(provider.name, key_index)]
                if state.dropped:
                    continue
                active.append((key_index, state))
                if state.cooldown_until <= now:
                    available.append((key_index, state))

            if available:
                key_index, _ = available[0]
                self._next_key_indices[provider.name] = key_index % key_count
                return key_index
            if not active:
                return None

            key_index, state = min(active, key=lambda entry: entry[1].cooldown_until)
            delay = max(0.0, state.cooldown_until - now)
            print(
                f"{provider.name} keys cooling; sleeping {delay:g}s "
                f"until key {key_index} is available"
            )
            time.sleep(delay)

    def create(self, **kwargs: Any) -> Any:
        self.last_attempt = None
        failures: list[str] = []
        request = dict(kwargs)
        requested_model = request.pop("model", None)
        model_role = request.pop("model_role", "extraction")
        requested_timeout = request.pop("timeout", None)
        for provider_index, provider in enumerate(self.providers):
            if not provider.api_keys:
                failures.append(f"{provider.name}: no API keys configured")
                continue

            provider_failure: tuple[int, str] | None = None
            model_name = (
                provider.translation_model if model_role == "translation" else provider.model
            )
            resolved_model = model_name or requested_model or provider.model
            cache_path = (
                _gemini_cache_path(resolved_model, request) if provider.name == "gemini" else None
            )
            if cache_path is not None:
                cached_response = _read_gemini_cache(cache_path)
                if cached_response is not None:
                    self.gemini_cache_hits += 1
                    self.last_attempt = ModelAttempt(
                        provider=provider.name,
                        model=resolved_model,
                        key_index=1,
                    )
                    return cached_response
                self.gemini_cache_misses += 1
            server_error_retries = 0
            connection_errors = 0
            while True:
                key_index = self._next_available_key(provider)
                if key_index is None:
                    break
                api_key = provider.api_keys[key_index - 1]
                key_state = self.key_states[(provider.name, key_index)]
                client = OpenAI(
                    base_url=provider.base_url,
                    api_key=api_key,
                    max_retries=0,
                    timeout=requested_timeout or _COMPLETION_TIMEOUT,
                )
                try:
                    response = client.chat.completions.create(
                        model=resolved_model,
                        timeout=requested_timeout or _COMPLETION_TIMEOUT,
                        **request,
                    )
                except APIStatusError as error:
                    status_code = error.status_code
                    reason = (
                        "429 rate limited"
                        if status_code == 429
                        else f"HTTP {status_code} server error"
                        if 500 <= status_code < 600
                        else f"HTTP {status_code}"
                    )
                    failures.append(f"{provider.name} {model_name} key {key_index}: {reason}")
                    provider_failure = (key_index, reason)
                    connection_errors = 0
                    if (
                        status_code == 404
                        and provider.name == "gemini"
                        and model_role != "translation"
                        and provider.model == "gemini-3.5-flash"
                        and provider.translation_model
                        and resolved_model == provider.model
                    ):
                        resolved_model = provider.translation_model
                        cache_path = _gemini_cache_path(resolved_model, request)
                        provider_failure = None
                        server_error_retries = 0
                        continue
                    if status_code != 429:
                        key_state.consecutive_429s = 0
                        key_state.cooldown_until = 0.0
                    if status_code in _IMMEDIATE_FAILOVER_STATUSES:
                        break
                    if status_code == 429:
                        key_state.consecutive_429s += 1
                        key_state.cooldown_until = time.monotonic() + _retry_after_seconds(error)
                        if key_state.consecutive_429s >= 3:
                            key_state.dropped = True
                            print(
                                f"{provider.name} key {key_index}: dropped after "
                                f"{key_state.consecutive_429s} consecutive 429s"
                            )
                        else:
                            remaining = max(0.0, key_state.cooldown_until - time.monotonic())
                            print(
                                f"{provider.name} key {key_index}: 429 rate limited; "
                                f"cooling down for {remaining:g}s"
                            )
                        connection_errors = 0
                        continue
                    if not 500 <= status_code < 600:
                        raise
                    if server_error_retries < len(_RETRY_BACKOFF_SECONDS):
                        delay = _RETRY_BACKOFF_SECONDS[server_error_retries]
                        server_error_retries += 1
                        print(f"{provider.name} key {key_index}: {reason}, retrying in {delay}s")
                        time.sleep(delay)
                    else:
                        break
                except (
                    APITimeoutError,
                    APIConnectionError,
                    TimeoutError,
                    ConnectionError,
                ) as error:
                    reason = (
                        "timeout"
                        if isinstance(error, (APITimeoutError, TimeoutError))
                        else "connection error"
                    )
                    failures.append(f"{provider.name} {model_name} key {key_index}: {reason}")
                    provider_failure = (key_index, reason)
                    key_state.consecutive_429s = 0
                    key_state.cooldown_until = 0.0
                    connection_errors += 1
                    if connection_errors < len(provider.api_keys):
                        print(f"{provider.name} key {key_index}: {reason}, trying another key")
                        continue
                    break
                else:
                    key_state.consecutive_429s = 0
                    key_state.cooldown_until = 0.0
                    print(f"{provider.name} key {key_index} served request")
                    self.last_attempt = ModelAttempt(
                        provider=provider.name,
                        model=resolved_model,
                        key_index=key_index,
                    )
                    if cache_path is not None:
                        _write_gemini_cache(cache_path, response)
                    return response

            if provider_failure is not None:
                next_provider = next(
                    (
                        candidate
                        for candidate in self.providers[provider_index + 1 :]
                        if candidate.api_keys
                    ),
                    None,
                )
                if next_provider is not None:
                    key_index, reason = provider_failure
                    print(
                        f"{provider.name} key {key_index}: {reason}, "
                        f"trying {next_provider.name} key 1"
                    )

        raise ModelUnavailableError(failures)


def create_model_client() -> CompletionRouter:
    """Build a completion router from provider and credential environment variables."""
    return CompletionRouter(_providers_from_env())
