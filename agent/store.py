"""Build a store from a folder of PDFs, the way a new hire would on the Documents screen."""
from pathlib import Path

import agent  # noqa: F401  (docs/ on sys.path)
import store
from parse import ParseError


def build_store(paths, db_path, *, confirm=True):
    """Ingest each PDF (parse, redact, extract) into db_path; return one line per file skipped.

    confirm=True marks every extracted field confirmed, standing in for a person who checked
    each value against its page. A value no document states is still missing, and documents
    that disagree still conflict. The problem lines name the file only, never its text.
    """
    problems = []
    for path in map(Path, paths):
        try:
            store.ingest_file(path, db_path=db_path)
        except ParseError as error:
            problems.append(f"skipped {path.name}: {error}".replace(str(path), path.name))
    if confirm:
        for field in store.get_fields(db_path=db_path):
            if field["status"] != "confirmed":
                store.confirm_field(field["id"], db_path=db_path)
    return problems
