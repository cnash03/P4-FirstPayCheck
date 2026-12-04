"""The agent loop: Haiku 5.5 calling the tools, as a stream of chat events.

    for event in run_agent(question, profile, db_path):   # or chat_agent, the app's signature
        ...

Events are the chat contract in api/chat.py: tool_call / tool_result for each call, text for
the answer, then done ({agent, model, answer, tool_calls, blocked_calls, citations, usage}),
or a single error event instead of done. agent/run.py writes done's fields as the eval's log.

tool_calls lists the calls that ran (search, and calculators that returned status "ok");
blocked_calls lists calculator attempts that did not run (blocked on a missing value, refused
by the calculator, or a call the tools refused), so "no calculator ran" means what it says.
"""
import json
import os

import anthropic

import agent  # noqa: F401  (docs/ on sys.path)
import store
from cite import parse_citations
from api.profile import QUIZ_KEYS

from .fake import FakeClient
from .prompt import SYSTEM, SYSTEM_NO_TOOLS
from .tools import ToolBox, ToolError

MODEL = "claude-haiku-5-5"
MAX_CALLS = 8
MAX_TOKENS = 16000
EFFORT = "medium"
FAKE_CLIENT_ENV = "FIRSTPAYCHECK_FAKE_CLIENT"
# What the model is told about the person: the quiz answers and the dashboard's choices.
PROFILE_KEYS = (*QUIZ_KEYS, "health_plan", "retirement_401k_percent", "retirement_401k_per_year",
                "retirement_401k_type", "espp_percent", "hsa_per_year", "savings_goal_per_check", "age")
# Typed in on the Documents screen's Pay card; used ahead of the documents when set.
TYPED_KEYS = ("annual_salary", "pay_frequency", "start_date", "bonus_percent", "bonus_paid", "extra_pay_per_check")


def make_client():
    """The scripted client when FIRSTPAYCHECK_FAKE_CLIENT names a turns file, else the real one."""
    path = os.environ.get(FAKE_CLIENT_ENV)
    return FakeClient.from_file(path) if path else anthropic.Anthropic()


def _about(profile, question):
    facts = {key: profile.get(key) for key in PROFILE_KEYS}
    text = f"My quiz answers and choices:\n{json.dumps(facts)}"
    typed = {key: profile[key] for key in TYPED_KEYS if profile.get(key) is not None}
    if typed:
        text += ("\n\nPay details typed in by me on the Documents screen (the calculators use these "
                 f"ahead of my documents):\n{json.dumps(typed)}")
    return f"{text}\n\nMy question: {question}"


def _pages(db_path):
    blocks = []
    for doc in store.list_documents(db_path):
        for page in range(1, doc["n_pages"] + 1):
            blocks.append(f"[{doc['doc']} p{page}]\n{store.get_page(doc['doc'], page, db_path)}")
    return "\n\n".join(blocks)


def _usage(response):
    u = response.usage
    return {"model": MODEL, "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
            "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", 0) or 0,
            "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", 0) or 0}


def _conversation(history, user):
    """The earlier turns, then the new question, as messages that start with the person and take
    turns: a leading answer is dropped, empty turns skipped, back-to-back turns of one side joined."""
    messages = []
    for turn in [*history, {"role": "user", "content": user}]:
        text = (turn.get("content") or "").strip()
        if not text or (not messages and turn["role"] != "user"):
            continue
        if messages and messages[-1]["role"] == turn["role"]:
            messages[-1]["content"] += f"\n\n{text}"
        else:
            messages.append({"role": turn["role"], "content": text})
    return messages


def run_agent(question, profile, db_path, *, no_tools=False, client=None, history=()):
    """Answer one question, after the conversation so far (history: [{"role", "content"}], oldest
    first); yields the chat events. See the module docstring."""
    client = client or make_client()
    tools = ToolBox(profile, db_path)
    if no_tools:
        system, user = SYSTEM_NO_TOOLS, f"My documents:\n\n{_pages(db_path)}\n\n{_about(profile, question)}"
    else:
        system, user = SYSTEM, _about(profile, question)
    request = {"model": MODEL, "max_tokens": MAX_TOKENS, "output_config": {"effort": EFFORT},
               "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]}
    if not no_tools:
        request["tools"] = tools.definitions()
    messages = _conversation(history, user)
    tool_calls, blocked_calls, usage = [], [], []

    for _ in range(MAX_CALLS):
        try:
            response = client.messages.create(**request, messages=messages)
        except anthropic.APIError as error:
            yield {"type": "error", "message": f"The model could not be reached ({type(error).__name__}): {error}"}
            return
        usage.append(_usage(response))

        if response.stop_reason == "end_turn":
            answer = "".join(b.text for b in response.content if b.type == "text").strip()
            yield {"type": "text", "text": answer}
            yield {"type": "done", "agent": "claude", "model": MODEL, "answer": answer, "tool_calls": tool_calls,
                   "blocked_calls": blocked_calls, "citations": parse_citations(answer), "usage": usage}
            return
        if response.stop_reason != "tool_use":
            reason = {"refusal": "the model declined to answer",
                      "max_tokens": "the answer ran past the length limit"}.get(response.stop_reason, response.stop_reason)
            yield {"type": "error", "message": f"No answer: {reason}."}
            return

        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in (b for b in response.content if b.type == "tool_use"):
            call_id = f"t{len(tool_calls) + len(blocked_calls) + 1}"
            yield {"type": "tool_call", "id": call_id, "name": block.name, "args": block.input}
            try:
                result = tools.run(block.name, block.input)
            except Exception as error:   # a refused call (ToolError) or anything a tool raised: tell the model
                message = str(error) if isinstance(error, ToolError) else f"the tool failed ({type(error).__name__})"
                result = {"error": message}
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": message, "is_error": True})
                blocked_calls.append({"name": block.name, "args": block.input, "result": result})
            else:
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": json.dumps(ToolBox.for_model(result))})
                ran = block.name == "search_documents" or result.get("status") == "ok"
                (tool_calls if ran else blocked_calls).append({"name": block.name, "args": block.input, "result": result})
            yield {"type": "tool_result", "id": call_id, "name": block.name, "result": result}
        messages.append({"role": "user", "content": results})

    yield {"type": "error", "message": f"No answer after {MAX_CALLS} model calls."}


def chat_agent(question, profile, db_path, history=()):
    """The app's agent signature (api/chat.py AGENTS)."""
    yield from run_agent(question, profile, db_path, history=history)
