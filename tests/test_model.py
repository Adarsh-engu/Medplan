from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest
from openai import APIStatusError, APITimeoutError
from openai.types.chat import ChatCompletion

from medplain import model
from medplain.model import ModelUnavailableError, create_model_client


def _status_error(status_code: int, *, retry_after: str | None = None) -> APIStatusError:
    request = httpx.Request("POST", "https://provider.test/v1/chat/completions")
    headers = {"Retry-After": retry_after} if retry_after is not None else None
    response = httpx.Response(status_code, request=request, headers=headers)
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
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.delenv("GROQ_TRANSLATE_MODEL", raising=False)

    providers = model._providers_from_env()

    assert providers[0].translation_model == "gemini-3.5-flash-lite"
    assert providers[1].model == "openai/gpt-oss-120b"
    assert providers[1].translation_model == "openai/gpt-oss-20b"


def test_single_gemini_api_key_environment_variable_is_supported(monkeypatch) -> None:
    _configure_env(monkeypatch, gemini_keys="")
    monkeypatch.delenv("GEMINI_API_KEYS", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "single-gemini-key")

    providers = model._providers_from_env()

    assert providers[0].api_keys == ("single-gemini-key",)


def test_gemini_flash_404_falls_back_to_flash_lite(monkeypatch) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one")
    response = ChatCompletion.model_validate(
        {
            "id": "chatcmpl-lite-fallback",
            "choices": [
                {
                    "finish_reason": "stop",
                    "index": 0,
                    "message": {"content": "fallback response", "role": "assistant"},
                }
            ],
            "created": 1,
            "model": "gemini-3.5-flash-lite",
            "object": "chat.completion",
        }
    )
    first_client = _mock_provider_client(_status_error(404))
    fallback_client = _mock_provider_client(response)
    clients = iter((first_client, fallback_client))
    monkeypatch.setattr(model, "OpenAI", lambda **kwargs: next(clients))

    client = create_model_client()
    result = client.chat.completions.create(messages=[{"role": "user", "content": "test"}])

    assert result is response
    assert first_client.chat.completions.create.call_args.kwargs["model"] == "gemini-3.5-flash"
    assert fallback_client.chat.completions.create.call_args.kwargs["model"] == (
        "gemini-3.5-flash-lite"
    )
    assert client.last_attempt.model == "gemini-3.5-flash-lite"


def test_identical_gemini_request_uses_cached_response(monkeypatch, tmp_path) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one")
    monkeypatch.setattr(model, "GEMINI_CACHE_DIR", tmp_path / "gemini-cache")
    response = ChatCompletion.model_validate(
        {
            "id": "chatcmpl-test",
            "choices": [
                {
                    "finish_reason": "stop",
                    "index": 0,
                    "message": {"content": "diagnosis [S1]", "role": "assistant"},
                }
            ],
            "created": 1,
            "model": "gemini-3.5-flash",
            "object": "chat.completion",
        }
    )
    provider_client = _mock_provider_client(response)
    created: list[dict[str, object]] = []

    def fake_openai(**kwargs):
        created.append(kwargs)
        return provider_client

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    client = create_model_client()
    request = {
        "messages": [
            {"role": "system", "content": "Extract a diagnosis."},
            {"role": "user", "content": "Synthetic summary source."},
        ],
        "temperature": 0,
    }

    first = client.chat.completions.create(**request)
    second = client.chat.completions.create(**request)

    assert first.choices[0].message.content == "diagnosis [S1]"
    assert second.choices[0].message.content == "diagnosis [S1]"
    assert provider_client.chat.completions.create.call_count == 1
    assert len(created) == 1
    assert client.gemini_cache_misses == 1
    assert client.gemini_cache_hits == 1
    cached_files = list((tmp_path / "gemini-cache").glob("*.json"))
    assert len(cached_files) == 1
    assert len(cached_files[0].stem) == 64


@pytest.mark.parametrize("status_code", [429, 503])
def test_gemini_error_responses_are_not_cached(monkeypatch, tmp_path, status_code) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one")
    cache_dir = tmp_path / "gemini-cache"
    monkeypatch.setattr(model, "GEMINI_CACHE_DIR", cache_dir)
    response = ChatCompletion.model_validate(
        {
            "id": "chatcmpl-fallback",
            "choices": [
                {
                    "finish_reason": "stop",
                    "index": 0,
                    "message": {"content": "fallback", "role": "assistant"},
                }
            ],
            "created": 1,
            "model": "llama-test",
            "object": "chat.completion",
        }
    )

    def fake_openai(**kwargs):
        if kwargs["api_key"] == "gemini-one":
            return _mock_provider_client(
                _status_error(status_code, retry_after="0" if status_code == 429 else None)
            )
        return _mock_provider_client(response)

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    client = create_model_client()

    result = client.chat.completions.create(messages=[{"role": "user", "content": "request"}])

    assert result.choices[0].message.content == "fallback"
    assert client.gemini_cache_misses == 1
    assert not cache_dir.exists()


def test_second_gemini_key_answers_before_groq_is_tried(monkeypatch, capsys) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one, gemini-two")
    delays: list[float] = []
    monkeypatch.setattr(model.time, "sleep", delays.append)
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
    assert delays == []
    assert len(created) == 2
    assert created[0]["max_retries"] == 0
    assert created[0]["timeout"].connect == 20
    assert created[0]["timeout"].read == 60
    assert clients[0].chat.completions.create.call_args.kwargs["model"] == ("gemini-3.5-flash")
    assert clients[0].chat.completions.create.call_args.kwargs["timeout"].connect == 20
    assert client.last_attempt.label == "gemini 3.5-flash key 2"
    assert "gemini key 2 served request" in capsys.readouterr().out


def test_all_rate_limited_keys_wait_until_earliest_cooldown(monkeypatch) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one,gemini-two")
    clock = [100.0]
    delays: list[float] = []
    responses = [
        _status_error(429, retry_after="10"),
        _status_error(429, retry_after="20"),
        object(),
    ]
    created: list[str] = []

    def fake_openai(**kwargs):
        created.append(kwargs["api_key"])
        return _mock_provider_client(responses[len(created) - 1])

    def fake_sleep(seconds: float) -> None:
        delays.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    monkeypatch.setattr(model.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(model.time, "sleep", fake_sleep)
    client = create_model_client()

    result = client.chat.completions.create(messages=[{"role": "user", "content": "test"}])

    assert result is responses[2]
    assert created == ["gemini-one", "gemini-two", "gemini-one"]
    assert delays == [10]
    assert clock[0] == 110.0


def test_key_is_dropped_after_three_consecutive_429s(monkeypatch, capsys) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one,gemini-two")
    response = object()
    created: list[str] = []

    def fake_openai(**kwargs):
        api_key = kwargs["api_key"]
        created.append(api_key)
        result = _status_error(429, retry_after="0") if api_key == "gemini-one" else response
        return _mock_provider_client(result)

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    client = create_model_client()

    for _ in range(3):
        assert client.chat.completions.create(messages=[]) is response

    state = client.key_states[("gemini", 1)]
    assert state.consecutive_429s == 3
    assert state.dropped
    assert created == ["gemini-one", "gemini-two"] * 3
    assert "gemini key 1: dropped after 3 consecutive 429s" in capsys.readouterr().out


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
    clock = [100.0]

    def fake_openai(**kwargs):
        created.append(kwargs)
        return clients[len(created) - 1]

    monkeypatch.setattr(model, "OpenAI", fake_openai)
    monkeypatch.setattr(model.time, "monotonic", lambda: clock[0])

    def fake_sleep(seconds: int) -> None:
        delays.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(model.time, "sleep", fake_sleep)
    client = create_model_client()

    assert client.chat.completions.create(messages=[]) is response
    assert len(created) == 3
    assert [entry["api_key"] for entry in created] == ["gemini-one"] * 3
    assert delays == [60, 60]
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

    assert provider_client.chat.completions.create.call_args.kwargs["model"] == ("fast-gemini")
    assert provider_client.chat.completions.create.call_args.kwargs["timeout"].read == 25
    assert created[0]["timeout"].read == 25
    assert client.last_attempt.label == "gemini fast-gemini key 1"


def test_groq_answers_only_after_all_gemini_keys_return_429(monkeypatch) -> None:
    _configure_env(monkeypatch, gemini_keys="gemini-one,gemini-two")
    response = object()
    clients = [_mock_provider_client(_status_error(429, retry_after="0")) for _ in range(6)]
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
    monkeypatch.setenv("GEMINI_MODEL", "custom-gemini-model")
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
        return _mock_provider_client(
            _status_error(status, retry_after="0" if status == 429 else None)
        )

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
