"""Provider failover for OpenAI-compatible chat-completion APIs."""

import os
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import httpx
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    OpenAI,
)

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


class ModelUnavailableError(RuntimeError):
    """All configured provider keys failed with a retryable error."""

    def __init__(self, failures: list[str]) -> None:
        self.failures = tuple(failures)
        details = "\n".join(f"- {failure}" for failure in failures)
        super().__init__(f"All configured model attempts failed:\n{details}")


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
            _comma_separated_keys(os.getenv("GEMINI_API_KEYS")),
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
            os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            os.getenv("GROQ_TRANSLATE_MODEL", "llama-3.1-8b-instant"),
        ),
    }
    return tuple(
        Provider(name, *provider_settings[name])
        for name in provider_order
    )


class CompletionRouter:
    """Expose the OpenAI chat-completions interface with ordered key failover."""

    def __init__(self, providers: tuple[Provider, ...]) -> None:
        self.providers = providers
        self.last_attempt: ModelAttempt | None = None
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self.create)
        )

    def create(self, **kwargs: Any) -> Any:
        self.last_attempt = None
        failures: list[str] = []
        request = dict(kwargs)
        requested_model = request.pop("model", None)
        model_role = request.pop("model_role", "extraction")
        requested_timeout = request.pop("timeout", None)
        attempts = [
            (provider, key_index, api_key)
            for provider in self.providers
            for key_index, api_key in enumerate(provider.api_keys, start=1)
        ]

        for provider in self.providers:
            if not provider.api_keys:
                failures.append(f"{provider.name}: no API keys configured")
        for attempt_index, (provider, key_index, api_key) in enumerate(attempts):
            next_attempt = (
                attempts[attempt_index + 1]
                if attempt_index + 1 < len(attempts)
                else None
            )
            client = OpenAI(
                base_url=provider.base_url,
                api_key=api_key,
                max_retries=0,
                timeout=requested_timeout or _COMPLETION_TIMEOUT,
            )
            try:
                model_name = (
                    provider.translation_model
                    if model_role == "translation"
                    else provider.model
                )
                response = client.chat.completions.create(
                    model=model_name or requested_model or provider.model,
                    timeout=requested_timeout or _COMPLETION_TIMEOUT,
                    **request,
                )
            except APIStatusError as error:
                status_code = error.status_code
                if status_code != 429 and not 500 <= status_code < 600:
                    raise
                reason = (
                    "429 rate limited"
                    if status_code == 429
                    else f"HTTP {status_code} server error"
                )
                failures.append(
                    f"{provider.name} {model_name} key {key_index}: {reason}"
                )
                if next_attempt is not None:
                    next_provider, next_key_index, _ = next_attempt
                    next_label = (
                        f"key {next_key_index}"
                        if next_provider.name == provider.name
                        else f"{next_provider.name} key {next_key_index}"
                    )
                    print(
                        f"{provider.name} key {key_index}: {reason}, "
                        f"trying {next_label}"
                    )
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
                failures.append(
                    f"{provider.name} {model_name} key {key_index}: {reason}"
                )
                if next_attempt is not None:
                    next_provider, next_key_index, _ = next_attempt
                    next_label = (
                        f"key {next_key_index}"
                        if next_provider.name == provider.name
                        else f"{next_provider.name} key {next_key_index}"
                    )
                    print(
                        f"{provider.name} key {key_index}: {reason}, "
                        f"trying {next_label}"
                    )
            else:
                self.last_attempt = ModelAttempt(
                    provider=provider.name,
                    model=model_name,
                    key_index=key_index,
                )
                return response

        raise ModelUnavailableError(failures)


def create_model_client() -> CompletionRouter:
    """Build a completion router from provider and credential environment variables."""
    return CompletionRouter(_providers_from_env())
