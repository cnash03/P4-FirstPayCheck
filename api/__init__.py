"""FirstPaycheck API: FastAPI routes over the documents code (docs/) and the engine (engine/).

It holds no math. Every number comes from a calculator in engine/ or a field in the store;
this package only decides which confirmed field feeds which calculator argument.

    uvicorn api.main:app        # http://localhost:8000/docs lists every route
"""
import sys
from pathlib import Path

# docs/ is a folder of scripts, not a package (as in tests/docs/conftest.py), so its modules
# are imported by name: store, search, cite, parse.
_DOCS = str(Path(__file__).resolve().parents[1] / "docs")
if _DOCS not in sys.path:
    sys.path.insert(0, _DOCS)
