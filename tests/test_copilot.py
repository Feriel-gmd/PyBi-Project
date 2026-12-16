import asyncio
from types import SimpleNamespace

import pytest

from app.copilot import service


@pytest.mark.parametrize(
    "body",
    [[], {"message": "not an object"}, {"message": {"content": ""}}],
)
def test_invalid_ollama_responses_are_reported_cleanly(
    body: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeResponse:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> object:
            return body

    class FakeAsyncClient:
        def __init__(self, *, timeout: float) -> None:
            assert timeout == 2

        async def __aenter__(self) -> "FakeAsyncClient":
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        async def post(self, *_args: object, **_kwargs: object) -> FakeResponse:
            return FakeResponse()

    monkeypatch.setattr(
        service,
        "get_settings",
        lambda: SimpleNamespace(
            copilot_max_context_chars=1000,
            copilot_max_history_messages=12,
            copilot_max_message_chars=6000,
            ollama_base_url="http://127.0.0.1:11434/api",
            ollama_api_key="",
            ollama_model="test",
            ollama_timeout_seconds=2,
        ),
    )
    monkeypatch.setattr(service.httpx, "AsyncClient", FakeAsyncClient)

    with pytest.raises(service.OllamaError, match="invalid response|empty response"):
        asyncio.run(service.generate_reply("hello", [], {}))
