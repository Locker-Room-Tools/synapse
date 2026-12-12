from typing import Any

from research.benchmarks.chains import Chain, questions, score_batch, score_path

CASE = Chain("entry.py", "run", 9, "via.py", "middle", 10, "target.py", "finish")


def test_questions_hide_intermediate_labels_and_include_cross_file_hops() -> None:
    prompts = set()
    for lang in ("py", "ts"):
        for case in questions(lang):
            assert len({case.start_file, case.via_file, case.end_file}) > 1
            assert case.first > 0 and case.second > 0
            prompts.add(case.prompt())
    assert len(prompts) == 64
    assert CASE.via not in CASE.prompt()


def test_path_needs_both_labeled_sites_and_trusted_calls() -> None:
    reply: dict[str, Any] = {
        "status": "found",
        "nodes": [
            {"file": f, "n": n}
            for f, n in (("entry.py", "run"), ("via.py", "middle"), ("target.py", "finish"))
        ],
        "hops": [
            {"file": f, "line": line, "res": "scoped", "use": "invocation"}
            for f, line in (("entry.py", 9), ("via.py", 10))
        ],
    }
    assert score_path(CASE, reply) == "verified"
    reply["hops"][0]["line"] = 8
    assert score_path(CASE, reply) == "review"
    reply["hops"][0]["line"] = 9
    reply["hops"][1]["res"] = "unique-name"
    assert score_path(CASE, reply) == "review"
    assert score_path(CASE, {"status": "not-found"}) == "not-found"


def test_batch_requires_shared_handle_and_marks_heuristic_evidence() -> None:
    first = ["handle", "middle", 1, 7, [[0, 9, "scoped", "medium", "invocation"]]]
    second = ["handle", "middle", 1, 7, [[1, 10, "exact", "high", "invocation"]]]
    reply = {
        "files": ["entry.py", "via.py"],
        "symbols": [{"n": "run", "callees": [first]}, {"n": "finish", "callers": [second]}],
    }
    assert score_batch(CASE, reply) == "verified"
    second[4] = [[1, 10, "unique-name", "medium", "invocation"]]
    assert score_batch(CASE, reply) == "weak"
    second[0] = "different"
    assert score_batch(CASE, reply) == "missing"
