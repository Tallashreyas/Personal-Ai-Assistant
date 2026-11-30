import json
import time

import httpx
import pytest

import local_llm
from config import settings

MESSAGES = [{"role": "system", "content": "s"}, {"role": "user", "content": "hi"}]


@pytest.fixture
def ollama(monkeypatch):
    """Route local_llm's client through a handler: install(handler) -> list of requests."""
    monkeypatch.setattr(settings, "ollama_url", "http://ollama.test")
    monkeypatch.setattr(settings, "ollama_model", "gemma:2b")
    monkeypatch.setattr(settings, "ollama_num_gpu", None)
    monkeypatch.setattr(settings, "ollama_keep_alive", "30m")
    monkeypatch.setattr(settings, "ollama_num_ctx", 8192)
    monkeypatch.setattr(local_llm, "_status", {"state": "idle", "detail": None})

    def install(handler):
        requests = []

        def record(request):
            requests.append(request)
            return handler(request)

        monkeypatch.setattr(local_llm, "_client", httpx.Client(transport=httpx.MockTransport(record)))
        return requests

    return install


def body(request):
    return json.loads(request.read().decode())


def test_chat_posts_messages_and_returns_the_reply(ollama):
    requests = ollama(lambda r: httpx.Response(200, json={"message": {"role": "assistant", "content": "  hi there \n"}}))

    assert local_llm.chat(MESSAGES, options={"temperature": 0.2}) == "hi there"

    sent = body(requests[0])
    assert requests[0].url == "http://ollama.test/api/chat"
    assert sent["messages"] == MESSAGES and sent["stream"] is False
    assert sent["options"]["temperature"] == 0.2
    assert sent["options"]["num_ctx"] == 8192
    assert sent["keep_alive"] == "30m"  # keeps the model loaded, so later answers stay fast
    assert "gpu" not in sent["options"] and "num_gpu" not in sent["options"]


def test_stream_yields_pieces_until_done(ollama):
    lines = [
        {"message": {"content": "Hel"}, "done": False},
        {"message": {"content": "lo"}, "done": False},
        {"message": {"content": ""}, "done": True},
    ]
    requests = ollama(lambda r: httpx.Response(200, content="\n".join(json.dumps(x) for x in lines).encode()))

    assert list(local_llm.chat_stream(MESSAGES)) == ["Hel", "lo"]
    assert body(requests[0])["stream"] is True


def test_an_answer_cut_off_by_the_length_limit_says_so(ollama):
    lines = [{"message": {"content": "Part one"}, "done": False}, {"message": {"content": ""}, "done": True, "done_reason": "length"}]
    ollama(lambda r: httpx.Response(200, content="\n".join(json.dumps(x) for x in lines).encode()))
    assert list(local_llm.chat_stream(MESSAGES)) == ["Part one", local_llm.CUT_OFF_NOTE]

    ollama(lambda r: httpx.Response(200, json={"message": {"content": "Whole"}, "done": True, "done_reason": "length"}))
    assert local_llm.chat(MESSAGES) == "Whole" + local_llm.CUT_OFF_NOTE
    ollama(lambda r: httpx.Response(200, json={"message": {"content": "Whole"}, "done": True, "done_reason": "stop"}))
    assert local_llm.chat(MESSAGES) == "Whole"


def test_stream_error_line_raises(ollama):
    ollama(lambda r: httpx.Response(200, content=b'{"message":{"content":"Hi"}}\n{"error":"out of memory"}\n'))

    with pytest.raises(RuntimeError, match="out of memory"):
        list(local_llm.chat_stream(MESSAGES))


def test_connection_refused_says_start_ollama(ollama):
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    ollama(refuse)

    with pytest.raises(RuntimeError, match="isn't running at http://ollama.test"):
        local_llm.chat(MESSAGES)
    with pytest.raises(RuntimeError, match="isn't running"):
        list(local_llm.chat_stream(MESSAGES))


def test_missing_model_says_pull_it(ollama):
    ollama(lambda r: httpx.Response(404, json={"error": "model 'gemma:2b' not found"}))

    with pytest.raises(RuntimeError, match=r"ollama pull gemma:2b"):
        local_llm.chat(MESSAGES)
    with pytest.raises(RuntimeError, match=r"ollama pull gemma:2b"):
        list(local_llm.chat_stream(MESSAGES))


def test_timeout_names_the_setting(ollama):
    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    ollama(slow)

    with pytest.raises(RuntimeError, match="OLLAMA_TIMEOUT"):
        local_llm.chat(MESSAGES)


def test_warm_up_loads_the_model_with_the_same_load_options(ollama):
    requests = ollama(lambda r: httpx.Response(200, json={"done": True, "done_reason": "load"}))

    local_llm.warm_up()
    local_llm.chat(MESSAGES)

    warm, real = body(requests[0]), body(requests[1])
    assert warm["messages"] == []  # an empty chat request only loads the model
    assert warm["keep_alive"] == real["keep_alive"] == "30m"
    # Different load options would make Ollama load the model again on the first question.
    assert warm["options"]["num_ctx"] == real["options"]["num_ctx"]


def test_start_warm_up_runs_once_in_the_background(ollama):
    def slow_load(request):
        time.sleep(0.2)
        return httpx.Response(200, json={"done": True})

    requests = ollama(slow_load)

    assert local_llm.start_warm_up() is True
    assert local_llm.start_warm_up() is False  # already loading
    assert local_llm.llm_status()["state"] == "loading"
    for _ in range(50):
        if local_llm._status["state"] != "loading":
            break
        time.sleep(0.05)
    assert local_llm._status["state"] == "ready"
    assert len(requests) == 1


@pytest.mark.parametrize(
    "running, expected",
    [
        ([{"name": "gemma:2b", "model": "gemma:2b"}], "ready"),
        ([{"name": "llama3.2:latest", "model": "llama3.2:latest"}], "not_loaded"),
        ([], "not_loaded"),
    ],
)
def test_llm_status_asks_ollama_what_is_loaded(ollama, running, expected):
    ollama(lambda r: httpx.Response(200, json={"models": running}))

    assert local_llm.llm_status() == {"model": "gemma:2b", "state": expected, "detail": None}


def test_llm_status_matches_latest_tag(ollama, monkeypatch):
    monkeypatch.setattr(settings, "ollama_model", "llama3.2")
    ollama(lambda r: httpx.Response(200, json={"models": [{"name": "llama3.2:latest"}]}))

    assert local_llm.llm_status()["state"] == "ready"


def test_llm_status_offline_and_error(ollama, monkeypatch):
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    ollama(refuse)
    assert local_llm.llm_status()["state"] == "offline"

    ollama(lambda r: httpx.Response(200, json={"models": []}))
    monkeypatch.setattr(local_llm, "_status", {"state": "error", "detail": "Model gemma:2b isn't pulled."})
    assert local_llm.llm_status() == {"model": "gemma:2b", "state": "error", "detail": "Model gemma:2b isn't pulled."}


def test_old_ollama_api_url_setting_still_works(monkeypatch):
    import config

    monkeypatch.delenv("OLLAMA_URL", raising=False)
    monkeypatch.setenv("OLLAMA_API_URL", "http://localhost:11434/api/generate")
    assert config._ollama_url() == "http://localhost:11434"
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9999/")
    assert config._ollama_url() == "http://127.0.0.1:9999"


@pytest.mark.parametrize("raw, expected", [("30m", "30m"), ("-1", -1), ("600", 600), ("1.5", 1.5)])
def test_keep_alive_accepts_durations_and_seconds(raw, expected):
    import config

    assert config._keep_alive(raw) == expected
