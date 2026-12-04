"""Ask the agent one question about a folder of documents.

    python agent/run.py "<question>" --docs samples/ --profile eval/profiles/default.json --log run.json
    python agent/run.py "<question>" --docs samples/ --no-tools      # the baseline: documents only

The PDFs directly in --docs are parsed, redacted and read into a temporary store, and every value
read is treated as confirmed, as if the person checked each one on the Documents screen
(--unconfirmed leaves them unconfirmed, to try the asking path). A value no document gives still
makes the agent ask.

Writes {answer, tool_calls, blocked_calls, citations, usage, model} to --log (default:
$FIRSTPAYCHECK_AGENT_LOG_DIR or data/agent_logs/<time>.json), prints the answer, exits 0. If the
model can't answer, prints why to stderr, writes no log and exits 1. Calls the Claude API (costs
tokens) unless FIRSTPAYCHECK_FAKE_CLIENT names a file of scripted turns (agent/fake.py).
"""
import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:   # run as a script: python agent/run.py
    sys.path.insert(0, str(ROOT))

from agent.loop import run_agent  # noqa: E402
from agent.prompt import DISCLAIMER  # noqa: E402
from agent.store import build_store  # noqa: E402
from api.profile import Profile, merged  # noqa: E402
from pydantic import ValidationError  # noqa: E402

LOG_DIR_ENV = "FIRSTPAYCHECK_AGENT_LOG_DIR"
LOG_KEYS = ("answer", "tool_calls", "blocked_calls", "citations", "usage", "model")


def load_profile(path):
    """The quiz answers and choices from a profile JSON (the app's or the eval's), checked like the
    app checks them. None: defaults (nothing answered).

    Nothing is dropped quietly, so the tools never run on a value the person didn't give: a key the
    app doesn't know is named on stderr (except notes starting with "_"), and a value that fails
    the app's checks is named and left unanswered, so the agent asks for it instead of crashing.
    """
    data = json.loads(Path(path).read_text()) if path else {}
    for key in data:
        if key not in Profile.model_fields and not key.startswith("_"):
            print(f"profile: ignoring {key!r}, which the app doesn't know", file=sys.stderr)
    known = {k: v for k, v in data.items() if k in Profile.model_fields}
    while True:
        try:
            return merged({}, known)
        except ValidationError as error:
            bad = {str(e["loc"][0]) for e in error.errors() if e["loc"]} & set(known)
            if not bad:   # an error tied to no single answer: nothing safe to drop
                raise
            for key in sorted(bad):
                print(f"profile: {key!r} isn't a valid answer, so it's treated as not answered", file=sys.stderr)
                known.pop(key, None)


def default_log_path():
    folder = Path(os.environ.get(LOG_DIR_ENV) or ROOT / "data" / "agent_logs")
    return folder / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("question")
    p.add_argument("--docs", required=True, type=Path, help="folder of PDFs (the ones directly inside it)")
    p.add_argument("--profile", type=Path, help="quiz answers as JSON, e.g. eval/profiles/default.json")
    p.add_argument("--log", type=Path, help="where to write the result JSON")
    p.add_argument("--no-tools", action="store_true", help="baseline: same model, documents only, no calculators")
    p.add_argument("--unconfirmed", action="store_true", help="leave the values read from the documents unconfirmed")
    args = p.parse_args(argv)

    if not args.docs.is_dir():
        print(f"--docs: {args.docs} is not a folder", file=sys.stderr)
        return 2
    profile = load_profile(args.profile)
    pdfs = sorted(f for f in args.docs.iterdir() if f.suffix.lower() == ".pdf")

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "store.sqlite"
        for problem in build_store(pdfs, db, confirm=not args.unconfirmed):
            print(problem, file=sys.stderr)
        last = None
        for event in run_agent(args.question, profile, db, no_tools=args.no_tools):
            last = event
    if last is None or last["type"] != "done":
        print(last["message"] if last else "No answer.", file=sys.stderr)
        return 1

    log = args.log or default_log_path()
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(json.dumps({k: last[k] for k in LOG_KEYS}, indent=2) + "\n")
    print(f"{last['answer']}\n\n{DISCLAIMER}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
