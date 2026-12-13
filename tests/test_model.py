from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest
from openai import APIStatusError, APITimeoutError

from medplain import model
from medplain.model import ModelUnavailableError, create_model_client


def _status_error(status_code: int) -> APIStatusError:
    request = httpx.Request("POST", "https://provider.test/v1/chat/completions")
    response = httpx.Response(status_code, request=request)
    return APIStatusError(
        f"HTTP {status_code}",
        response=response,
        body=None,
    )


def _mock_provider_client(result: Any) -> MagicMock:
    client = MagicMock()
    if isinstance(result, BaseException):
        client.chat.completions.create.side_effect = result
    else:
        client.chat.completions.create.return_value = result
    return client


def _configure_env(monkeypatch, *, gemini_keys: str, groq_key: str = "groq-key") -> None:
    monkeypatch.setattr(model.time, "sleep", lambda _seconds: None)
    monkeypatch.setenv("GEMINI_API_KEYS", gemini_keys)
    monkeypatch.setenv("GROQ_API_KEY", groq_key)
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "gemini,groq")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash")
    monkeypatch.setenv("GROQ_MODEL", "llama-test")


def test_provider_translation_model_defaults(monkeypatch) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one")
    monkeypatch.delenv("GEMINI_TRANSLATE_MODEL", raising=False)
    monkeypatch.delenv("GROQ_TRANSLATE_MODEL", raising=False)

    providers = model._providers_from_env()

    assert providers[0].translation_model == "gemini-3.5-flash-lite"
    assert providers[1].translation_model == "llama-3.1-8b-instant"


def test_second_gemini_key_answers_before_groq_is_tried(monkeypatch) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one, gemini-two")
    response = object()
    clients = [
        _mock_provider_client(_status_error(429)),
        _mock_provider_client(response),
    ]
    created: list[dict[str, object]] = []

    def fake_openai(**kwargs):
        created.append(kwargs)
        return clients[len(created) - 1]

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    client = create_model_client()

    result = client.chat.completions.create(
        model="caller-model",
        messages=[{"role": "user", "content": "test"}],
    )

    assert result is response
    assert [entry["api_key"] for entry in created] == ["gemini-one", "gemini-two"]
    assert len(created) == 2
    assert created[0]["max_retries"] == 0
    assert created[0]["timeout"].connect == 20
    assert created[0]["timeout"].read == 60
    assert clients[0].chat.completions.create.call_args.kwargs["model"] == (
        "gemini-3.5-flash"
    )
    assert clients[0].chat.completions.create.call_args.kwargs["timeout"].connect == 20
    assert client.last_attempt.label == "gemini 3.5-flash key 2"


def test_provider_retries_rate_limit_twice_then_succeeds(monkeypatch) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one")
    response = object()
    clients = [
        _mock_provider_client(_status_error(429)),
        _mock_provider_client(_status_error(429)),
        _mock_provider_client(response),
    ]
    created: list[dict[str, object]] = []
    delays: list[int] = []

    def fake_openai(**kwargs):
        created.append(kwargs)
        return clients[len(created) - 1]

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    monkeypatch.setattr(model.time, "sleep", delays.append)
    client = create_model_client()

    assert client.chat.completions.create(messages=[]) is response
    assert len(created) == 3
    assert [entry["api_key"] for entry in created] == ["gemini-one"] * 3
    assert delays == [2, 5]
    assert client.last_attempt.label == "gemini 3.5-flash key 1"


def test_translation_uses_provider_specific_model_and_25_second_read_timeout(
    monkeypatch,
) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one")
    monkeypatch.setenv("GEMINI_TRANSLATE_MODEL", "fast-gemini")
    monkeypatch.setenv("GROQ_TRANSLATE_MODEL", "fast-groq")
    provider_client = _mock_provider_client(object())
    created: list[dict[str, object]] = []

    def fake_openai(**kwargs):
        created.append(kwargs)
        return provider_client

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    client = create_model_client()

    client.chat.completions.create(
        model_role="translation",
        timeout=httpx.Timeout(connect=20, read=25, write=60, pool=20),
        messages=[],
    )

    assert provider_client.chat.completions.create.call_args.kwargs["model"] == (
        "fast-gemini"
    )
    assert provider_client.chat.completions.create.call_args.kwargs["timeout"].read == 25
    assert created[0]["timeout"].read == 25
    assert client.last_attempt.label == "gemini fast-gemini key 1"


def test_groq_answers_only_after_all_gemini_keys_return_429(monkeypatch) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one,gemini-two")
    response = object()
    clients = [_mock_provider_client(_status_error(429)) for _ in range(6)]
    clients.append(_mock_provider_client(response))
    created: list[dict[str, object]] = []

    def fake_openai(**kwargs):
        created.append(kwargs)
        return clients[len(created) - 1]

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    client = create_model_client()

    result = client.chat.completions.create(
        model="caller-model",
        messages=[{"role": "user", "content": "test"}],
    )

    assert result is response
    assert [entry["api_key"] for entry in created] == [
        "gemini-one",
        "gemini-two",
        "gemini-one",
        "gemini-two",
        "gemini-one",
        "gemini-two",
        "groq-key",
    ]
    assert client.last_attempt.label == "groq llama-test key 1"


def test_bad_request_fails_over_immediately_to_groq(monkeypatch) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one,gemini-two")
    response = object()
    clients = [_mock_provider_client(_status_error(400)), _mock_provider_client(response)]
    created: list[dict[str, object]] = []

    def fake_openai(**kwargs):
        created.append(kwargs)
        return clients[len(created) - 1]

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    client = create_model_client()

    assert client.chat.completions.create(model="caller-model", messages=[]) is response
    assert [entry["api_key"] for entry in created] == ["gemini-one", "groq-key"]
    assert client.last_attempt.label == "groq llama-test key 1"


def test_not_found_fails_over_immediately_to_groq(monkeypatch) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one,gemini-two")
    response = object()
    clients = [_mock_provider_client(_status_error(404)), _mock_provider_client(response)]
    created: list[dict[str, object]] = []

    def fake_openai(**kwargs):
        created.append(kwargs)
        return clients[len(created) - 1]

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    client = create_model_client()

    assert client.chat.completions.create(model="caller-model", messages=[]) is response
    assert [entry["api_key"] for entry in created] == ["gemini-one", "groq-key"]
    assert client.last_attempt.label == "groq llama-test key 1"


def test_unauthorized_fails_over_immediately_to_groq(monkeypatch) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one,gemini-two")
    response = object()
    clients = [_mock_provider_client(_status_error(401)), _mock_provider_client(response)]
    created: list[dict[str, object]] = []

    def fake_openai(**kwargs):
        created.append(kwargs)
        return clients[len(created) - 1]

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    client = create_model_client()

    assert client.chat.completions.create(model="caller-model", messages=[]) is response
    assert [entry["api_key"] for entry in created] == ["gemini-one", "groq-key"]
    assert client.last_attempt.label == "groq llama-test key 1"


def test_provider_timeout_fails_over_to_fallback(monkeypatch, capsys) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one")
    response = object()
    request = httpx.Request("POST", "https://provider.test/v1/chat/completions")
    clients = [
        _mock_provider_client(APITimeoutError(request=request)),
        _mock_provider_client(response),
    ]
    created: list[dict[str, object]] = []

    def fake_openai(**kwargs):
        created.append(kwargs)
        return clients[len(created) - 1]

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    client = create_model_client()

    result = client.chat.completions.create(messages=[])

    assert result is response
    assert [entry["api_key"] for entry in created] == ["gemini-one", "groq-key"]
    assert client.last_attempt.label == "groq llama-test key 1"
    captured = capsys.readouterr()
    assert "gemini key 1: timeout, trying groq key 1" in captured.out
    assert captured.err == ""


@pytest.mark.parametrize("failure", [TimeoutError("timed out"), ConnectionError("offline")])
def test_timeout_and_connection_errors_fail_over_to_next_key(monkeypatch, failure) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one,gemini-two")
    response = object()
    clients = [
        _mock_provider_client(failure),
        _mock_provider_client(response),
    ]
    created: list[dict[str, object]] = []

    def fake_openai(**kwargs):
        created.append(kwargs)
        return clients[len(created) - 1]

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    client = create_model_client()

    assert client.chat.completions.create(messages=[]) is response
    assert [entry["api_key"] for entry in created] == ["gemini-one", "gemini-two"]


def test_exhausted_attempts_are_reported_one_per_line(monkeypatch) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one,gemini-two")
    created: list[dict[str, object]] = []

    def fake_openai(**kwargs):
        created.append(kwargs)
        status = 429 if kwargs["api_key"].startswith("gemini") else 502
        return _mock_provider_client(_status_error(status))

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    client = create_model_client()

    with pytest.raises(ModelUnavailableError) as error:
        client.chat.completions.create(
            model="caller-model",
            messages=[{"role": "user", "content": "test"}],
        )

    assert len(error.value.failures) == 12
    assert "gemini gemini-3.5-flash key 1: 429 rate limited" in str(error.value)
    assert "gemini gemini-3.5-flash key 2: 429 rate limited" in str(error.value)
    assert "groq llama-test key 1: HTTP 502 server error" in str(error.value)
    assert len(created) == 12
