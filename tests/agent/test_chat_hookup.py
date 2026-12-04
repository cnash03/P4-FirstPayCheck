"""The app's chat panel can use the real agent: FIRSTPAYCHECK_AGENT=claude picks it in api/chat.py."""
import json

from api import chat


def test_claude_agent_answers_through_the_chat_stream(store_db, profile, tmp_path, monkeypatch):
    turns = tmp_path / "turns.json"
    turns.write_text(json.dumps([{"content": [{"type": "text", "text": "Hello [benefits_guide.pdf p1]."}],
                                  "stop_reason": "end_turn", "usage": {"input_tokens": 10, "output_tokens": 5}}]))
    monkeypatch.setenv("FIRSTPAYCHECK_FAKE_CLIENT", str(turns))
    monkeypatch.setenv("FIRSTPAYCHECK_AGENT", "claude")
    events = list(chat.events("What is a deductible?", profile, store_db))
    assert events[-1]["type"] == "done" and events[-1]["agent"] == "claude"
    assert events[-1]["citations"] == [{"doc": "benefits_guide.pdf", "page": 1}]


def test_stub_is_still_the_default(store_db, profile, monkeypatch):
    monkeypatch.delenv("FIRSTPAYCHECK_AGENT", raising=False)
    assert list(chat.events("What is a deductible?", profile, store_db))[-1]["agent"] == "stub"
