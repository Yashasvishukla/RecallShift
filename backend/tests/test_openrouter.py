import json
from types import SimpleNamespace

import httpx
import pytest

from backend import knowledge_comparison as comparison, llm, reading, revision
from backend.provider_settings import DEFAULT_OPENROUTER_MODEL, configuration_issue, formatter_settings
from backend.tests.test_daily_practice import learner
from backend.tests.test_knowledge_comparison import CHAT, FEED, enable_formatter, review, save
from backend.tests.test_source_grounding import PASSAGE, QUESTION, capture, database, process


@pytest.fixture
def router(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_unused")
    monkeypatch.setenv("XAI_API_KEY", "xai-unused")
    requests = []

    def install(handler):
        def dispatch(request):
            assert request.url.host == "openrouter.ai"
            assert request.headers["authorization"] == "Bearer sk-or-test"
            requests.append(request)
            if request.method == "POST":
                payload = json.loads(request.content)
                assert request.url.path == "/api/v1/chat/completions"
                assert payload["model"] == formatter_settings().model
                assert payload["provider"]["require_parameters"]
                assert payload["provider"]["max_price"] == {"prompt": 0, "completion": 0, "request": 0}
                assert payload["max_tokens"] > 0
                assert payload["response_format"]["type"] == "json_schema"
                assert payload["response_format"]["json_schema"]["strict"] is True
                assert "models" not in payload and "reasoning_effort" not in payload
            return handler(request)

        transport = httpx.MockTransport(dispatch)
        monkeypatch.setattr(llm, "httpx", SimpleNamespace(
            Client=lambda **kw: httpx.Client(transport=transport, **kw),
            HTTPError=httpx.HTTPError, HTTPStatusError=httpx.HTTPStatusError))
        return requests

    return install


def completion(result, finish="stop"):
    return httpx.Response(200, json={"model": "hosted-model", "choices": [
        {"finish_reason": finish, "message": {"content": json.dumps(result)}}]})


@pytest.mark.parametrize("headers,metadata,seconds", [
    ({"Retry-After": "7"}, {}, 7),
    ({"Retry-After": "Tue, 14 Nov 2023 22:13:25 GMT"}, {}, 5),
    ({"X-RateLimit-Reset": "1700000060000", "Retry-After": "3"}, {}, 60),
    ({}, {"headers": {"X-RateLimit-Reset": 1700000030000}}, 30),
    ({}, {"provider_name": "private details"}, 3),
    ({"Retry-After": "invalid"}, {}, None),
    ({"Retry-After": "999999999999999999999999999"}, {}, None),
    ({}, {}, None),
])
def test_openrouter_retry_hints(monkeypatch, headers, metadata, seconds):
    monkeypatch.setattr(llm, "time", SimpleNamespace(time=lambda: 1700000000))
    response = httpx.Response(429, headers=headers, json={"error": {"metadata": metadata}})
    assert llm.openrouter_limit(response).retry_after == seconds


@pytest.mark.parametrize("failure", [
    "short", "revoked", "long", "changed", "expired", "upstream", "review", "batch", "persistent",
])
def test_comparison_resumes_after_throttling(router, monkeypatch, failure):
    client, _, _ = learner()
    enable_formatter(client, monkeypatch)
    selection = {"source_ids": [save(client, "Chat", CHAT), save(client, "Feed", FEED)]}
    path = "/reading/comparison"
    stages, waits = [], []
    now = 1000
    monkeypatch.setattr(comparison, "monotonic", lambda: now)
    monkeypatch.setattr(comparison, "_paused", {})

    def wait(delay):
        waits.append(delay)
        if failure == "revoked":
            client.put("/me", json={"timezone": "UTC", "budget": 5, "ai_processing": False}).raise_for_status()

    monkeypatch.setattr(comparison, "sleep", wait)
    extract, align, check = "design_decisions", "design_comparison", "design_evidence_review"
    limited = check if failure == "review" else align

    def handle(request):
        payload = json.loads(request.content)
        stage = payload["response_format"]["json_schema"]["name"]
        stages.append(stage)
        if stage == extract:
            text = json.loads(payload["messages"][1]["content"])["passages"][0]["text"]
            if failure == "batch" and text == CHAT and now == 1000:
                return httpx.Response(429, headers={"Retry-After": "90"})
            return completion({"decisions": [{"role": "Send updates", "scope": "proposed",
                "mechanism": {"ordinal": 0, "text": text.partition(". ")[0] + "."},
                "rationale": None, "tradeoff": None, "context": []}]})
        assert payload["max_tokens"] == 8192
        if stage == limited and failure == "persistent":
            return httpx.Response(429, headers={"Retry-After": "2"})
        if stage == limited and stages.count(limited) == 1 and failure != "batch":
            if failure == "upstream":
                return httpx.Response(200, json={"error": {"code": 429, "metadata": {"provider_name": "host"}}})
            delay = "2" if failure in ("short", "revoked") else "90"
            return httpx.Response(429, headers={"Retry-After": delay}, json={"error": "private details"})
        if stage == align:
            return completion({"rows": [{"question": "How are updates delivered?", "decision_ids": [0, 1]}]})
        assert stage == check
        return completion({"reviews": [review(0, [0, 1])]})

    router(handle)
    result = client.post(path, json=selection)
    if failure == "revoked":
        assert result.status_code == 409 and waits == [2] and stages == [extract, extract, align]
        return
    if failure == "persistent":
        assert result.status_code == 429 and waits == [2] and stages == [extract, extract, align, align]
        assert result.headers["retry-after"] == "2" and "rows" not in result.json()
        return
    if failure in ("short", "upstream"):
        assert waits == [3 if failure == "upstream" else 2]
    else:
        assert result.status_code == 429 and not waits and result.headers["retry-after"] == "90"
        assert "90 seconds" in result.text and "private details" not in result.text and "rows" not in result.json()
        now += 30
        early = client.post(path, json=selection)
        assert early.status_code == 429 and early.headers["retry-after"] == "60"
        if failure == "changed":
            client.put("/me", json={"timezone": "UTC", "budget": 5, "ai_processing": False}).raise_for_status()
            enable_formatter(client, monkeypatch)
        now += comparison.RESUME_SECONDS if failure == "expired" else 60
        result = client.post(path, json=selection)
    assert len(result.raise_for_status().json()["rows"]) == 1
    if failure in ("changed", "expired"):
        assert stages == [extract, extract, align, extract, extract, align, check]
    elif failure == "review":
        assert stages == [extract, extract, align, check, check]
    elif failure == "batch":
        assert stages == [extract, extract, extract, align, check]
    else:
        assert stages == [extract, extract, align, align, check]
    assert not comparison._paused


def test_openrouter_status_consent_and_switching_models(router, monkeypatch):
    client, _, _ = learner()
    source = save(client, "Chat", CHAT)
    path = f"/sources/{source}/digest"
    profile = {"timezone": "UTC", "budget": 5, "ai_processing": True}
    client.put("/me", json={**profile, "brief_provider": "groq"}).raise_for_status()

    def handle(request):
        if request.method == "GET":
            assert not request.content
            if request.url.path == "/api/v1/key":
                return httpx.Response(200, json={"data": {"label": "private"}})
            assert request.url.path == "/api/v1/models"
            return httpx.Response(200, json={"data": [{"id": DEFAULT_OPENROUTER_MODEL,
                                                        "supported_parameters": ["structured_outputs"]}]})
        return completion({"takeaway": 0, "sections": []})

    calls = router(handle)
    assert client.post(path + "/format").status_code == 403
    assert not calls
    settings = client.put("/me", json={**profile, "brief_provider": "openrouter"}).raise_for_status().json()
    assert settings["formatter_name"] == "OpenRouter" and settings["formatter_model"] == DEFAULT_OPENROUTER_MODEL
    status = client.get("/reading/formatter-status").raise_for_status().json()
    assert status["ok"] and "sk-or-" not in str((status, settings, formatter_settings()))
    assert [r.url.path for r in calls] == ["/api/v1/key", "/api/v1/models"]
    brief = client.post(path + "/format").raise_for_status().json()
    payload = json.loads(calls[-1].content)
    assert payload["reasoning"] == {"effort": "low"} and payload["max_tokens"] == 8192
    assert brief["provider"] == "openrouter" and brief["model"] == "hosted-model"
    assert brief["takeaway"] in CHAT
    assert client.post(path + "/format").json() == brief and len(calls) == 3
    monkeypatch.setenv("OPENROUTER_MODEL", "test/another-model:free")
    assert client.get(path).json()["revision"] is None
    updated = client.post(path + "/format").raise_for_status().json()
    assert updated["requested_model"] == "test/another-model:free" and len(calls) == 4
    assert "reasoning" not in json.loads(calls[-1].content)


def test_openrouter_comparison_import_and_examples_use_the_same_client(router, monkeypatch):
    client, _, _ = learner()
    enable_formatter(client, monkeypatch)
    ids = [save(client, "Chat", CHAT), save(client, "Feed", FEED)]
    stages = []

    def handle(request):
        payload = json.loads(request.content)
        stage = payload["response_format"]["json_schema"]["name"]
        data = json.loads(payload["messages"][1]["content"])
        stages.append(stage)
        if stage.startswith("design_"):
            assert payload["reasoning"] == {"effort": "low"}
            assert payload["max_tokens"] == (12288 if stage == "design_decisions" else 8192)
        else:
            assert "reasoning" not in payload
        if stage == "design_decisions":
            quote = data["passages"][0]["text"].partition(". ")[0] + "."
            return completion({"decisions": [{"role": "Deliver updates", "scope": "proposed",
                "mechanism": {"ordinal": 0, "text": quote}, "rationale": None, "tradeoff": None, "context": []}]})
        if stage == "design_comparison":
            return completion({"rows": [{"question": "How are updates delivered?", "decision_ids": [0, 1]}]})
        if stage == "design_evidence_review":
            return completion({"reviews": [review(0, [0, 1])]})
        if stage == "grounded_questions":
            return completion({"questions": [{"ordinal": 0, "prompt": QUESTION, "quote": PASSAGE}]})
        assert stage == "revision_examples"
        return completion({"entries": [{"category": "example", "excerpt": 0}]})

    router(handle)
    result = client.post("/reading/comparison", json={"source_ids": ids}).raise_for_status().json()
    assert [c["mechanism"] for c in result["rows"][0]["cells"]] == [t.partition(". ")[0] + "." for t in (CHAT, FEED)]
    path, _ = capture(client, generate=True)
    process(3)
    item, = client.get(path).raise_for_status().json()["candidates"]
    assert item["origin"] == "openrouter" and item["reference"] == PASSAGE
    examples = revision.select_examples(QUESTION, PASSAGE, [{"title": "Chat", "quote": CHAT}], formatter_settings())
    assert examples[0]["quote"] == CHAT
    assert stages == ["design_decisions", "design_decisions", "design_comparison", "design_evidence_review",
                      "grounded_questions", "revision_examples"]


@pytest.mark.parametrize("key,value,reason", [
    ("OPENROUTER_MODEL", "test/paid", "free_model"),
    ("OPENROUTER_MODEL", "https://openrouter.ai/meta/muse-ember-1.1:free", "free_model"),
    ("OPENROUTER_API_KEY", "", "missing_key"),
    ("OPENROUTER_API_KEY", "gsk_wrong", "wrong_provider"),
    ("LLM_PROVIDER", "openruter", "invalid_provider"),
])
def test_bad_config_never_calls_another_service(router, monkeypatch, key, value, reason):
    monkeypatch.setenv(key, value)
    config = formatter_settings()
    assert configuration_issue(config) == reason
    calls = router(lambda _: pytest.fail("unexpected traffic"))
    with pytest.raises(llm.ModelUnavailable) as error:
        llm.structured_response("prompt", {}, reading.ReadingNotes, "brief", config, timeout=1, max_tokens=100)
    assert error.value.reason == reason and not calls


@pytest.mark.parametrize("response,reason", [
    (httpx.Response(429, json={"error": "private details"}), "rate_limit"),
    (httpx.Response(401, json={"error": "private details"}), "credentials"),
    (httpx.Response(404, json={}), "model"),
    (completion({"takeaway": 0, "sections": []}, "length"), "truncated"),
    (completion({}, "content_filter"), "refused"),
    (httpx.Response(200, json={"error": {"code": 429}}), "rate_limit"),
    (completion({"takeaway": "invented", "sections": []}), "response"),
])
def test_openrouter_never_retries_with_paid_or_unvalidated_output(router, response, reason):
    calls = router(lambda _: response)
    with pytest.raises(llm.ModelUnavailable) as error:
        llm.structured_response("prompt", {}, reading.ReadingNotes, "brief", formatter_settings(), timeout=1, max_tokens=100)
    assert error.value.reason == reason and len(calls) == 1


@pytest.mark.parametrize("failure", ["length", "invalid", "persistent", "refused", "revoked", "rate_limit"])
def test_comparison_recovers_one_stage_without_bypassing_review_or_consent(router, monkeypatch, failure):
    client, _, _ = learner()
    enable_formatter(client, monkeypatch)
    ids = [save(client, "Chat", CHAT), save(client, "Feed", FEED)]
    budgets = []

    def handle(request):
        payload = json.loads(request.content)
        stage = payload["response_format"]["json_schema"]["name"]
        if stage == "design_decisions":
            text = json.loads(payload["messages"][1]["content"])["passages"][0]["text"]
            return completion({"decisions": [{"role": "Send updates", "scope": "proposed",
                "mechanism": {"ordinal": 0, "text": text.partition(". ")[0] + "."},
                "rationale": None, "tradeoff": None, "context": []}]})
        if stage == "design_comparison":
            return completion({"rows": [{"question": "How are updates delivered?", "decision_ids": [0, 1]}]})
        assert stage == "design_evidence_review"
        budgets.append(payload["max_tokens"])
        if failure == "revoked":
            client.put("/me", json={"timezone": "UTC", "budget": 5, "ai_processing": False}).raise_for_status()
        if failure == "refused":
            return completion({}, "content_filter")
        if failure == "rate_limit":
            return httpx.Response(429, json={"error": "private details"})
        if len(budgets) == 1 or failure == "persistent":
            if failure == "invalid":
                return completion({"reviews": "not a list"})
            return httpx.Response(200, json={"model": "hosted-model", "choices": [
                {"finish_reason": "length", "message": {"content": ""}}]})
        return completion({"reviews": [review(0, [0, 1])]})

    calls = router(handle)
    result = client.post("/reading/comparison", json={"source_ids": ids})
    assert len(calls) == 3 + len(budgets)
    if failure in ("refused", "revoked", "rate_limit"):
        assert budgets == [8192]
        assert result.status_code == {"revoked": 409, "refused": 502, "rate_limit": 429}[failure]
        assert "private details" not in result.text
    else:
        assert budgets == [8192, 16384]
        if failure == "persistent":
            assert result.status_code == 502
            assert "evidence review" in result.json()["detail"] and "output limit" in result.json()["detail"]
            assert "rows" not in result.json()
        else:
            assert len(result.raise_for_status().json()["rows"]) == 1
