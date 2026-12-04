"""The agent loop, driven by a scripted fake client: no model is called.

Each test scripts the model's turns and checks the events the app and the eval get.
"""
import json

from agent.fake import FakeClient
from agent.loop import MAX_CALLS, MODEL, run_agent
from agent.prompt import DISCLAIMER
from agent.store import build_store

from .conftest import ROOT, SAMPLES

Q = "My offer says 90k. What actually hits my account every two weeks?"


def use(*calls, text=None):
    """A turn that calls tools: use(("search_documents", {"query": "pay"}), ("paycheck", {}))."""
    blocks = ([{"type": "text", "text": text}] if text else []) + [
        {"type": "tool_use", "id": f"toolu_{i}", "name": name, "input": args} for i, (name, args) in enumerate(calls)]
    return {"content": blocks, "stop_reason": "tool_use", "usage": {"input_tokens": 1000, "output_tokens": 50}}


def say(text, stop="end_turn"):
    return {"content": [{"type": "text", "text": text}], "stop_reason": stop,
            "usage": {"input_tokens": 1200, "output_tokens": 80}}


def run(turns, profile, db, **kw):
    client = FakeClient(turns)
    return list(run_agent(Q, profile, db, client=client, **kw)), client


def test_tool_round_trip_events_and_done(profile, store_db):
    events, client = run([use(("search_documents", {"query": "salary pay frequency"}), ("paycheck", {})),
                          say("Your net pay is $2,071.21 a check [offer_letter.pdf p1].")], profile, store_db)
    kinds = [e["type"] for e in events]
    assert kinds[:4] == ["tool_call", "tool_result", "tool_call", "tool_result"]
    assert kinds[-1] == "done" and "text" in kinds
    assert events[0]["id"] == events[1]["id"] and events[0]["name"] == "search_documents"
    done = events[-1]
    assert done["agent"] == "claude" and done["model"] == MODEL
    assert done["answer"] == "Your net pay is $2,071.21 a check [offer_letter.pdf p1]."
    assert [c["name"] for c in done["tool_calls"]] == ["search_documents", "paycheck"]
    assert done["tool_calls"][1]["result"]["result"]["net_pay"] == 2071.21
    assert done["blocked_calls"] == []
    assert done["citations"] == [{"doc": "offer_letter.pdf", "page": 1}]
    # both results go back in one user message, matched to their tool_use ids
    last = client.requests[1]["messages"][-1]
    assert last["role"] == "user" and [b["tool_use_id"] for b in last["content"]] == ["toolu_0", "toolu_1"]
    assert "args" not in json.loads(last["content"][1]["content"])


def test_usage_one_entry_per_call(profile, store_db):
    events, _ = run([use(("paycheck", {})), say("done")], profile, store_db)
    usage = events[-1]["usage"]
    assert len(usage) == 2 and all(u["model"] == MODEL for u in usage)
    assert (usage[0]["input_tokens"], usage[0]["output_tokens"]) == (1000, 50)


def test_request_shape(profile, store_db):
    _, client = run([say("hi")], profile, store_db)
    req = client.requests[0]
    assert req["model"] == "claude-haiku-5-5" and req["max_tokens"] == 16000
    assert req["output_config"] == {"effort": "medium"}
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert [t["name"] for t in req["tools"]][0] == "search_documents"
    user = req["messages"][0]["content"]
    assert Q in user and '"filing_status": "single"' in user and '"typed":' not in user


def test_system_prompt_is_stable(profile, store_db):
    _, a = run([say("hi")], profile, store_db)
    _, b = run([say("hi")], profile, store_db)
    assert a.requests[0]["system"] == b.requests[0]["system"]
    assert a.requests[0]["tools"] == b.requests[0]["tools"]


def test_blocked_call_goes_to_blocked_calls(profile, tmp_path):
    db = tmp_path / "s.sqlite"
    build_store([SAMPLES / "benefits_guide.pdf"], db)
    events, client = run([use(("search_documents", {"query": "salary"}), ("paycheck", {})),
                          say("What is your salary?")], profile, db)
    done = events[-1]
    assert [c["name"] for c in done["tool_calls"]] == ["search_documents"]
    assert done["blocked_calls"][0]["name"] == "paycheck"
    assert done["blocked_calls"][0]["result"]["status"] == "blocked"
    sent = json.loads(client.requests[1]["messages"][-1]["content"][1]["content"])
    assert any(m["label"] == "your salary" for m in sent["missing"])
    assert any(e["type"] == "tool_result" and e["name"] == "paycheck" for e in events)   # the app still sees it


def test_tool_error_is_sent_back(profile, store_db):
    """Review Focus 2: a refused call goes back as an error; the run carries on."""
    events, client = run([use(("paycheck", {"health_plan": "HDHP"})), say("Which plan?")], profile, store_db)
    result = client.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True and "HDHP with HSA" in result["content"]
    done = events[-1]
    assert done["type"] == "done" and done["tool_calls"] == []
    assert done["blocked_calls"][0]["result"] == {"error": result["content"]}


def test_turn_limit(profile, store_db):
    events, client = run([use(("search_documents", {"query": "pay"}))] * (MAX_CALLS + 2), profile, store_db)
    assert events[-1]["type"] == "error" and len(client.requests) == MAX_CALLS
    assert not any(e["type"] == "done" for e in events)


def test_refusal_and_max_tokens_become_errors(profile, store_db):
    for stop in ("refusal", "max_tokens"):
        events, _ = run([say("partial", stop=stop)], profile, store_db)
        assert [e["type"] for e in events] == ["error"]


def test_api_error_becomes_one_error_event(profile, store_db):
    """Review Focus 4."""
    events, _ = run([use(("paycheck", {})), {"raise": "connection"}], profile, store_db)
    assert [e["type"] for e in events].count("error") == 1 and events[-1]["type"] == "error"
    assert not any(e["type"] == "done" for e in events)


def test_no_tools_sends_pages_not_tools(profile, store_db):
    import store
    events, client = run([say("About $2,400.")], profile, store_db, no_tools=True)
    req = client.requests[0]
    assert "tools" not in req
    user = req["messages"][0]["content"]
    assert "[benefits_guide.pdf p1]" in user and "[offer_letter.pdf p1]" in user
    assert store.get_page("benefits_guide.pdf", 1, store_db) in user
    assert not any(e["type"] in ("tool_call", "tool_result") for e in events)
    assert events[-1]["tool_calls"] == [] and events[-1]["answer"] == "About $2,400."


def test_typed_in_pay_is_shown_as_typed_by_the_person(profile, store_db):
    """The agent must know a salary came from the Pay card, not wonder where it came from."""
    _, client = run([say("hi")], {**profile, "annual_salary": 155000, "pay_frequency": "biweekly"}, store_db)
    user = client.requests[0]["messages"][0]["content"]
    assert '"annual_salary": 155000' in user and "typed in by me" in user


def test_the_answer_has_no_disclaimer_the_app_already_shows_one():
    from agent.prompt import SYSTEM, SYSTEM_NO_TOOLS
    assert DISCLAIMER not in SYSTEM and DISCLAIMER not in SYSTEM_NO_TOOLS


def test_disclaimer_comes_from_safety_file():
    wording = json.loads((ROOT / "safety" / "disclaimer.json").read_text())["chat_footer"]
    assert DISCLAIMER == wording


def test_fake_client_from_file(tmp_path):
    path = tmp_path / "turns.json"
    path.write_text(json.dumps([say("hi")]))
    response = FakeClient.from_file(path).messages.create(model=MODEL, messages=[])
    assert response.content[0].text == "hi" and response.stop_reason == "end_turn"


def test_unexpected_tool_failure_goes_back_as_an_error(profile, store_db, monkeypatch):
    """Anything a tool raises becomes an is_error result, not a crashed run."""
    from agent import tools
    monkeypatch.setattr(tools.ToolBox, "_search", lambda self, args: 1 / 0)
    events, client = run([use(("search_documents", {"query": "pay"})), say("Sorry.")], profile, store_db)
    result = client.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True and events[-1]["type"] == "done"


def test_history_goes_before_the_new_question(profile, store_db):
    history = [{"role": "user", "content": "Notion pays 150k base."},
               {"role": "assistant", "content": "Got it."}]
    client = FakeClient([say("ok")])
    list(run_agent("And the Denver job pays 100k. Compare.", profile, store_db, client=client, history=history))
    msgs = client.requests[0]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[0]["content"] == "Notion pays 150k base." and msgs[1]["content"] == "Got it."
    assert "And the Denver job" in msgs[2]["content"] and '"filing_status"' in msgs[2]["content"]


def test_history_is_made_to_alternate(profile, store_db):
    """A leading assistant turn is dropped, same-role turns are joined, empty ones skipped."""
    history = [{"role": "assistant", "content": "Hi!"}, {"role": "user", "content": "a"},
               {"role": "user", "content": "b"}, {"role": "assistant", "content": ""}]
    client = FakeClient([say("ok")])
    list(run_agent("c", profile, store_db, client=client, history=history))
    msgs = client.requests[0]["messages"]
    assert [m["role"] for m in msgs] == ["user"]
    assert msgs[0]["content"].startswith("a\n\nb\n\n") and "My question: c" in msgs[0]["content"]


def test_prompt_allows_labelled_general_knowledge_without_unsourced_numbers():
    """Questions beyond the documents (a state's retirement programs) get answered from general
    knowledge, said to be general, with no figure that lacks a tool or a named source."""
    from agent.prompt import SYSTEM
    assert "general information" in SYSTEM and "not from your documents" in SYSTEM
    assert "official source" in SYSTEM
