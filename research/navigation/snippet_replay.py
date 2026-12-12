"""Measure known Python use lines and hand-labeled evidence on the b6ee279 archive."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from research.navigation.snippets import SITES, Site
from synapse.core.index import SymbolIndex
from synapse.core.navigation import INSPECT_DEFAULT_TOKEN_BUDGET
from synapse.core.navigation.line_window import inspect_line_window
from synapse.core.navigation.snippet import inspect_snippet
from synapse.core.workspace import db_path


@dataclass(frozen=True, slots=True)
class Question:
    file: str
    line: int
    evidence: str
    recovery_line: int


# Literal evidence and one optional recovery location chosen from source before replay.
QUESTIONS = (
    Question("cli/installer.py", 75, 'if resolved_scope == "user":', 68),
    Question("cli/main.py", 146, "if grammar_names:", 144),
    Question("core/watch/debounce.py", 49, "else:", 48),
    Question("cli/main.py", 117, "portable=True", 123),
    Question("core/index/reads.py", 467, "offset=offset", 475),
    Question(
        "core/indexing/parser.py",
        1230,
        "receiver_call_bound_locally=receiver_call_bound_locally",
        1251,
    ),
    Question("cli/doctor.py", 100, "except ValueError as exc:", 101),
    Question("cli/doctor.py", 120, "resolved_scope = scope or adapter.default_scope", 118),
    Question(
        "cli/adapters/instructions.py", 260, "_require_project_target(get_adapter(agent_id))", 260
    ),
    Question("cli/installer.py", 345, "partial_message=_PARTIAL_MARKERS_MESSAGE", 349),
)


def replay(root: Path) -> dict[str, object]:
    database = db_path(root)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
        sites = [Site(*row) for row in connection.execute(SITES)]

    questions = {(f"src/synapse/{q.file}", q.line): q for q in QUESTIONS}
    totals: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    answers: dict[str, list[int]] = {}
    budget = INSPECT_DEFAULT_TOKEN_BUDGET
    with SymbolIndex(database).read_session() as reads:
        for site in sites:
            args = reads, root, site.caller, site.line, budget
            fixed = inspect_line_window(*args)
            candidate = inspect_snippet(*args)
            if max(len(fixed), len(candidate)) > 4 * budget:
                raise ValueError(f"Oversized response for {site}")
            fixed_text = json.loads(fixed)["window"]["text"]
            response = json.loads(candidate)
            statuses[response.get("snippet_rejected", "accepted")] += 1
            totals["window_chars"] += len(fixed)
            totals["snippet_chars"] += len(candidate)
            totals["snippet_with_fallback_chars"] += len(candidate)
            snippet_text = ""
            if "snippet" in response:
                snippet = response["snippet"]
                call = snippet["call"]["text"]
                if snippet["h"] != site.caller or snippet["line"] != site.line or not call:
                    raise ValueError(f"Misdirected snippet for {site}")
                snippet_text = call + "\n" + snippet.get("header", {}).get("text", "")
                totals["accepted_call_outside_window"] += call not in fixed_text
            else:
                totals["snippet_with_fallback_chars"] += len(fixed)
                totals["fallback_requests"] += 1

            question = questions.get((site.file, site.line))
            if question is None:
                continue
            for arm, wire, text in (
                ("window", fixed, fixed_text),
                ("snippet", candidate, snippet_text),
            ):
                first = question.evidence in text
                cost = len(wire)
                if not first:
                    retry = inspect_line_window(
                        reads, root, site.caller, question.recovery_line, budget
                    )
                    cost += len(retry)
                    if question.evidence not in json.loads(retry)["window"]["text"]:
                        raise ValueError(f"Unrecovered evidence for {question}")
                answers[f"{question.file}:{question.line}:{arm}"] = [1 if first else 2, cost]
    if len(answers) != 2 * len(QUESTIONS):
        raise ValueError("Missing pinned labels. Use an indexed b6ee279 archive.")
    return {
        "sites": len(sites),
        "statuses": statuses,
        "totals": totals,
        "requests_and_chars": answers,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    print(json.dumps(replay(parser.parse_args().root.resolve()), indent=2))
