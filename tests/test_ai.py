import json

import httpx
import pytest

from app.ai import inference, tasks
from app.ai.inference import InferenceError, complete, complete_json
from app.config import get_settings


@pytest.fixture()
def caii(monkeypatch):
    monkeypatch.setenv("CAII_BASE_URL", "https://caii.example/v1")
    monkeypatch.setenv("CAII_MODEL", "test-model")
    monkeypatch.setenv("CDP_TOKEN", "tok")
    get_settings.cache_clear()
    yield
    for key in ("CAII_BASE_URL", "CAII_MODEL", "CDP_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()


def reply(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def install(monkeypatch, handler):
    calls = []

    def wrapped(request: httpx.Request):
        body = json.loads(request.content)
        calls.append(body)
        return handler(len(calls), body, request)

    monkeypatch.setattr(inference, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(wrapped)))

    async def no_sleep(_):
        return None

    monkeypatch.setattr(inference.asyncio, "sleep", no_sleep)
    return calls


def test_bearer_token_prefers_jwt_then_env(tmp_path, monkeypatch):
    jwt = tmp_path / "jwt"
    jwt.write_text(json.dumps({"access_token": "from-jwt"}))
    monkeypatch.setenv("CAII_JWT_PATH", str(jwt))
    monkeypatch.setenv("CDP_TOKEN", "from-env")
    get_settings.cache_clear()
    assert inference.bearer_token() == "from-jwt"
    jwt.write_text(json.dumps({"access_token": "rotated"}))
    assert inference.bearer_token() == "rotated"
    jwt.unlink()
    assert inference.bearer_token() == "from-env"
    get_settings.cache_clear()


async def test_structured_output_fallback_chain(caii, monkeypatch):
    def handler(n, body, request):
        if n == 1:
            assert "response_format" in body
            return httpx.Response(400, json={"error": "unsupported"})
        if n == 2:
            assert "nvext" in body and "guided_json" in body["nvext"]
            assert "extra_body" not in body and "response_format" not in body
            return httpx.Response(422, json={"error": "nope"})
        assert "nvext" not in body and "response_format" not in body
        return reply('{"ok": true}')

    calls = install(monkeypatch, handler)
    text = await complete([{"role": "user", "content": "x"}], schema={"name": "S", "schema": {"type": "object"}})
    assert text == '{"ok": true}' and len(calls) == 3


async def test_503_backs_off_then_succeeds(caii, monkeypatch):
    def handler(n, body, request):
        return httpx.Response(503) if n < 3 else reply("fine")

    calls = install(monkeypatch, handler)
    assert await complete([{"role": "user", "content": "x"}]) == "fine"
    assert len(calls) == 3


async def test_persistent_503_gives_actionable_error(caii, monkeypatch):
    install(monkeypatch, lambda n, b, r: httpx.Response(503))
    with pytest.raises(InferenceError) as exc:
        await complete([{"role": "user", "content": "x"}])
    assert exc.value.status == 503 and "scaling" in str(exc.value)


async def test_401_rereads_token_once(caii, monkeypatch):
    seen = []

    def handler(n, body, request):
        seen.append(request.headers["authorization"])
        return httpx.Response(401) if n == 1 else reply("ok")

    install(monkeypatch, handler)
    assert await complete([{"role": "user", "content": "x"}]) == "ok"
    assert len(seen) == 2


async def test_concurrency_is_capped(caii, monkeypatch):
    import asyncio

    monkeypatch.setenv("CAII_MAX_CONCURRENCY", "2")
    get_settings.cache_clear()
    inference._semaphores.clear()
    running = {"now": 0, "peak": 0}

    async def slow_handler(request: httpx.Request):
        running["now"] += 1
        running["peak"] = max(running["peak"], running["now"])
        await asyncio.sleep(0.02)
        running["now"] -= 1
        return reply("ok")

    real_sleep = asyncio.sleep
    monkeypatch.setattr(inference, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(slow_handler)))
    await asyncio.gather(*[complete([{"role": "user", "content": "x"}]) for _ in range(6)])
    assert running["peak"] <= 2
    assert real_sleep is asyncio.sleep


async def test_complete_json_repairs_once(caii, monkeypatch):
    def handler(n, body, request):
        return reply("not json at all") if n == 1 else reply('```json\n{"headline": "Hello there", "lines": [{"text": "A fact", "source": "use_cases"}]}\n```')

    calls = install(monkeypatch, handler)
    out = await complete_json([{"role": "user", "content": "x"}], tasks.BriefOut)
    assert out.headline == "Hello there" and len(calls) == 2
    assert "rejected" in calls[1]["messages"][-1]["content"]


async def test_complete_json_gives_up_after_one_repair(caii, monkeypatch):
    calls = install(monkeypatch, lambda n, b, r: reply("{}"))
    with pytest.raises(InferenceError):
        await complete_json([{"role": "user", "content": "x"}], tasks.BriefOut)
    assert len(calls) == 2


async def test_brief_rejects_unknown_citation_then_repairs(caii, monkeypatch):
    facts = [{"source": "use_cases/a", "text": "A is late", "kind": "risk"}]

    def handler(n, body, request):
        source = "use_cases/zzz" if n == 1 else "use_cases/a"
        return reply(json.dumps({"headline": "Morning brief", "lines": [{"text": "A is late.", "source": source}]}))

    calls = install(monkeypatch, handler)
    brief = await tasks.write_brief(facts, {})
    assert brief["lines"][0]["source"] == "use_cases/a" and len(calls) == 2


async def test_notes_extraction_rejects_invented_ids(caii, monkeypatch):
    def item(uid):
        return json.dumps({"items": [{"use_case_id": uid, "kind": "note", "after": "Progress", "quote": "we made progress"}]})

    calls = install(monkeypatch, lambda n, b, r: reply(item("ghost" if n == 1 else "uc1")))
    out = await tasks.extract_updates("we made progress", [], {"uc1"})
    assert out.items[0].use_case_id == "uc1" and len(calls) == 2


async def test_advisory_requires_valid_case_ids(caii, monkeypatch):
    bad = json.dumps({"items": [{"title": "T", "evidence": "E", "action": "A", "case_ids": ["ghost"]}]})
    calls = install(monkeypatch, lambda n, b, r: reply(bad))
    with pytest.raises(InferenceError):
        await tasks.advisory("analysis", {"cases": []}, {"uc1"})
    assert len(calls) == 2


def test_copilot_act_without_ai_uses_local_rules(demo):
    row = next(r for r in demo.get("/api/portfolio").json()["rows"] if r["state"] == "Active" and r["stage"] == "Build")
    res = demo.post("/api/copilot/act", json={"request": f"set {row['name']} priority to Low"}).json()
    assert res["mode"] == "Local rules" and res["ops"]
    assert res["preview"]["ok"]
    unclear = demo.post("/api/copilot/act", json={"request": "do something clever"}).json()
    assert unclear["ops"] == [] and unclear["clarification"]


def test_copilot_act_with_ai_builds_ops_with_server_before_values(demo, caii, monkeypatch):
    row = demo.get("/api/portfolio").json()["rows"][0]
    out = {"summary": "Update sponsor", "ops": [{"op": "update_use_case", "id": row["id"], "fields": {"sponsor": "AI sponsor"}}], "clarification": ""}
    install(monkeypatch, lambda n, b, r: reply(json.dumps(out)))
    res = demo.post("/api/copilot/act", json={"request": "change the sponsor"}).json()
    op = res["ops"][0]
    assert op["before"]["sponsor"] == row["sponsor"]
    assert res["preview"]["ok"]
    assert next(r for r in demo.get("/api/portfolio").json()["rows"] if r["id"] == row["id"])["sponsor"] == row["sponsor"]
    assert demo.post("/api/change-sets/apply", json={"ops": res["ops"], "description": res["summary"]}).status_code == 200


def test_copilot_act_drops_unknown_ids(demo, caii, monkeypatch):
    out = {"summary": "x", "ops": [{"op": "update_use_case", "id": "ghost", "fields": {"sponsor": "S"}}], "clarification": ""}
    install(monkeypatch, lambda n, b, r: reply(json.dumps(out)))
    res = demo.post("/api/copilot/act", json={"request": "change"}).json()
    assert res["ops"] == [] and res["warnings"]


def test_chat_requires_configuration(demo):
    r = demo.post("/api/chat", json={"question": "hi"})
    assert r.status_code == 400


def test_chat_stream_and_citations(demo, caii, monkeypatch):
    def sse(n, body, request):
        if body.get("stream"):
            chunks = [{"choices": [{"delta": {"content": part}}]} for part in ("See ", "[[use_cases/uc1]]")]
            payload = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
            return httpx.Response(200, content=payload.encode(), headers={"content-type": "text/event-stream"})
        return reply("fine")

    install(monkeypatch, sse)
    r = demo.post("/api/chat/stream", json={"question": "what is late?"})
    assert r.status_code == 200
    lines = [json.loads(x) for x in r.text.splitlines() if x]
    assert "".join(x.get("a", "") for x in lines) == "See [[use_cases/uc1]]"


def test_chat_stream_keeps_reasoning_out_of_the_answer(demo, caii, monkeypatch):
    deltas = [
        {"reasoning_content": "We need", "content": None},
        {"reasoning_content": " to check.", "content": None},
        {"content": "\n\n"},
        {"content": "Two"},
        {"content": " use"},
        {"content": " cases"},
        {"content": " <think>hidden"},
        {"content": " note</th"},
        {"content": "ink> are late."},
    ]

    def sse(n, body, request):
        if body.get("stream"):
            payload = "".join(f"data: {json.dumps({'choices': [{'delta': d}]})}\n\n" for d in deltas) + "data: [DONE]\n\n"
            return httpx.Response(200, content=payload.encode(), headers={"content-type": "text/event-stream"})
        return reply("fine")

    install(monkeypatch, sse)
    r = demo.post("/api/chat/stream", json={"question": "what is late?"})
    assert r.status_code == 200
    lines = [json.loads(x) for x in r.text.splitlines() if x]
    assert "".join(x.get("a", "") for x in lines) == "Two use cases  are late."
    assert "".join(x.get("r", "") for x in lines) == "We need to check.hidden note"


def test_inference_errors_become_json_with_status(demo, caii, monkeypatch):
    install(monkeypatch, lambda n, b, r: httpx.Response(404))
    r = demo.post("/api/chat", json={"question": "hi"})
    assert r.status_code == 404 and "CAII_BASE_URL" in r.json()["detail"]


def test_review_flow_local_rules(demo):
    row = next(r for r in demo.get("/api/portfolio").json()["rows"] if r["state"] == "Active")
    text = f"{row['name']}: we finished the architecture design review today.\nRandom unrelated chatter."
    made = demo.post("/api/reviews", json={"title": "Standup", "text": text, "use_ai": False})
    assert made.status_code == 200, made.text
    review = made.json()
    assert review["mode"] == "Local rules"
    accepted = [i["id"] for i in review["items"] if i.get("op")]
    done = demo.post(f"/api/reviews/{review['id']}/apply", json={"accept": accepted})
    assert done.status_code == 200
    assert accepted
    decisions = {i["id"]: i["decision"] for i in demo.get(f"/api/reviews/{review['id']}").json()["items"]}
    assert all(decisions[i] == "Applied" for i in accepted)


def test_file_extraction_formats(client):
    import io
    import zipfile

    assert client.post("/api/files/extract", files={"file": ("n.txt", b"hello", "text/plain")}).json()["text"] == "hello"
    vtt = b"WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nSpeaker: hello there\n"
    assert "hello there" in client.post("/api/files/extract", files={"file": ("n.vtt", vtt, "text/vtt")}).json()["text"]
    eml = b"From: a@b.c\nTo: d@e.f\nSubject: New idea\n\nPlease consider a fraud model."
    text = client.post("/api/files/extract", files={"file": ("m.eml", eml, "message/rfc822")}).json()["text"]
    assert "New idea" in text and "fraud model" in text
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Docx paragraph</w:t></w:r></w:p></w:body></w:document>')
    assert client.post("/api/files/extract", files={"file": ("d.docx", buf.getvalue(), "application/octet-stream")}).json()["text"] == "Docx paragraph"
    assert client.post("/api/files/extract", files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 400


def test_intake_draft_with_duplicate_detection(demo):
    existing = demo.get("/api/portfolio").json()["rows"][0]
    r = demo.post("/api/intake/draft", json={"text": f"Subject: {existing['name']}\n\nWe would like this again."})
    assert r.status_code == 200
    body = r.json()
    assert body["draft"]["name"].startswith(existing["name"][:10])
    assert any(d["id"] == existing["id"] for d in body["duplicates"])
    fresh = demo.post("/api/intake/draft", json={"text": "Subject: Zebra migration forecasting\n\nPredict zebra herd movement."}).json()
    assert fresh["duplicates"] == []
