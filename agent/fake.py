"""A scripted stand-in for anthropic.Anthropic, so tests and the CLI contract test call no model.

    client = FakeClient([turn, turn, ...])      # or FakeClient.from_file("turns.json")
    client.messages.create(**request)           # returns the next turn; records the request

A turn is {"content": [blocks], "stop_reason": "...", "usage": {"input_tokens", "output_tokens"}},
with blocks shaped like the API's ({"type": "text", "text"} or {"type": "tool_use", "id", "name",
"input"}). {"raise": "connection"} raises anthropic.APIConnectionError instead, as a dropped
connection would. `agent/run.py` uses this client when FIRSTPAYCHECK_FAKE_CLIENT names a file.
"""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2

USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


class _Messages:
    def __init__(self, client):
        self.client = client

    def create(self, **request):
        self.client.requests.append(copy.deepcopy(request))
        if not self.client.turns:
            raise AssertionError("FakeClient ran out of scripted turns")
        turn = self.client.turns.pop(0)
        if "raise" in turn:
            raise anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
        usage = {key: turn.get("usage", {}).get(key, 0) for key in USAGE_KEYS}
        return SimpleNamespace(content=[SimpleNamespace(**block) for block in turn["content"]],
                               stop_reason=turn["stop_reason"], usage=SimpleNamespace(**usage),
                               model=request.get("model"))


class FakeClient:
    def __init__(self, turns):
        self.turns = list(turns)
        self.requests = []
        self.messages = _Messages(self)

    @classmethod
    def from_file(cls, path):
        return cls(json.loads(Path(path).read_text()))
