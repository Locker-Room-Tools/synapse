"""Private, read-only Codex A/B sessions on the frozen cycle 61 questions."""

import json
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from secrets import SystemRandom, token_hex
from typing import Any

from research.benchmarks.follow60 import prepare, request
from research.benchmarks.follow61 import LOOKUPS, TASKS
from research.benchmarks.trial import wire
from research.benchmarks.trial56 import load, save
from research.navigation.orient62 import compact

type Row = dict[str, Any]

SESSIONS = "abcdefgh"
TARGETS = (
    ("src/MediatR/Wrappers/NotificationHandlerWrapper.cs", 20),
    ("FastMember/ObjectReader.cs", 27),
    ("src/alphabet.rs", 79),
    ("src/lib.rs", 630),
    ("src/lib.rs", 231),
    ("src/tree.rs", 670),
    ("src/memmem/mod.rs", 421),
    ("src/buffer/mod.rs", 72),
)


def assignment(session: str, task: int) -> str:
    if session not in tuple(SESSIONS) or task not in range(1, len(TASKS) + 1):
        raise ValueError("Unknown session or task")
    block, role = divmod(SESSIONS.index(session), 4)
    candidate = (role + task - 1 + block) % 2
    return (("plain", "numbered"), ("normal", "compact"))[role // 2][candidate]


def numbered(raw: str) -> str:
    """Label displayed source without dropping any evidence to make room."""
    data = json.loads(raw)
    if "first" in data and "lines" in data:
        data["lines"] = [f"{i}|{line}" for i, line in enumerate(data["lines"], data["first"])]
        return wire(data)
    for symbol in data.get("symbols", []):
        src = symbol.get("src")
        if src and "text" in src:
            start, end = src["lines"]
            lines = src["text"].split("\n")
            if len(lines) != end - start + 1:
                return raw
            src["text"] = "\n".join(f"{i}|{line}" for i, line in enumerate(lines, start))
    result = wire(data)
    return result if len(result) <= data["budget"]["budget_tokens"] * 4 else raw


def response(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
    if action == "show" and not args:
        if arm in ("plain", "numbered"):
            question = case["question"]
            raw = wire(case["full"])
            if arm == "numbered":
                raw = numbered(raw)
            return wire(dict(question=question, evidence=json.loads(raw)))
        name, question = LOOKUPS[task - 1]
        raw = request(case, "full", "orient", [name])
        if arm == "compact":
            raw = compact(raw)
        return wire(dict(name=name, question=question, evidence=json.loads(raw)))
    raw = request(case, "full", action, args)
    if arm == "numbered" and action in ("read", "inspect"):
        return numbered(raw)
    if arm == "compact" and action == "orient":
        return compact(raw)
    return raw


def replay(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
    try:
        return response(case, arm, task, action, args)
    except (ValueError, OSError) as exc:
        return wire(dict(error=str(exc)))


@dataclass(frozen=True, slots=True)
class Trial:
    sessions: str = SESSIONS
    count: int = len(TASKS)
    reply: Callable[[Row, str, int, str, list[str]], str] = replay
    routes_only: bool = False
    assign: Callable[[str, int], str] = assignment

    def arm(self, session: str, task: int) -> str:
        if session not in tuple(self.sessions) or not 1 <= task <= self.count:
            raise ValueError("Unknown session or task")
        return self.assign(session, task)


def record(
    base: Path, session: str, task: int, action: str, args: list[str], trial: Trial = Trial()
) -> str:
    arm = trial.arm(session, task)
    folder = base / str(task)
    log = folder / session
    rows = load(log) if log.exists() else []
    if (not rows) != (action == "show") or (rows and rows[-1]["action"] == "answer"):
        raise ValueError("Start once with show and stop after answer")
    if action == "answer":
        if len(args) != 1:
            raise ValueError("Expected one JSON answer")
        answer = json.loads(args[0])
        if (
            not isinstance(answer, dict)
            or not isinstance(answer.get("fact"), str)
            or not answer["fact"].strip()
            or not isinstance(answer.get("sites"), list)
        ):
            raise ValueError("Expected fact and sites")
        reply = "Recorded"
    else:
        if len(rows) >= 7:
            raise ValueError("Submit an answer after six follow-ups")
        case = json.loads((folder / "case").read_text())
        reply = trial.reply(case, arm, task, action, args)
    with log.open("a") as stream:
        print(wire(dict(action=action, args=args, reply=reply)), file=stream)
    return reply


def location_ok(case: Row, task: int, route: bool, sites: list[list[Any]]) -> bool:
    if not route:
        return sites == [list(TARGETS[task - 1])]
    return any(
        len(path) == len(sites) and all(site in hop for site, hop in zip(sites, path, strict=True))
        for path in case["paths"]
    )


def blind(base: Path, trial: Trial = Trial()) -> None:
    tokenize = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    records, packets = [], []
    for session in trial.sessions:
        for task in range(1, trial.count + 1):
            folder = base / str(task)
            case = json.loads((folder / "case").read_text())
            arm = trial.arm(session, task)
            log = load(folder / session)
            if (
                not 2 <= len(log) <= 8
                or log[-1]["action"] != "answer"
                or log[0]["action"] != "show"
                or any(r["action"] in ("answer", "show") for r in log[1:-1])
            ):
                raise ValueError("Incomplete session")
            for row in log[:-1]:
                if row["reply"] != trial.reply(case, arm, task, row["action"], row["args"]):
                    raise ValueError(f"Changed reply in session {session}, task {task}")
            answer = json.loads(log[-1]["args"][0])
            route = trial.routes_only or arm in ("plain", "numbered")
            alias = token_hex(8)
            packets.append(
                dict(
                    id=alias,
                    key=("R" if route else "L") + str(task),
                    question=json.loads(log[0]["reply"])["question"],
                    fact=answer["fact"],
                )
            )
            calls = log[:-1]
            records.append(
                dict(
                    id=alias,
                    arm=arm,
                    session=session,
                    task=task,
                    locations=location_ok(case, task, route, answer["sites"]),
                    actions=Counter(r["action"] for r in calls),
                    errors=sum("error" in json.loads(r["reply"]) for r in calls),
                    requests=sum(len(tokenize(wire([r["action"], *r["args"]]))) for r in calls),
                    replies=sum(len(tokenize(r["reply"])) for r in calls),
                    answer=len(tokenize(wire(answer))),
                )
            )
    SystemRandom().shuffle(packets)
    save(base / "private.jsonl", records)
    save(base / "judge.jsonl", packets)


def join(base: Path, trial: Trial = Trial()) -> list[Row]:
    records = load(base / "private.jsonl")
    scores = load(base / "scores.jsonl")
    by_id = {r["id"]: r["pass"] for r in scores}
    if (
        len(by_id) != len(scores)
        or len(by_id) != len(records)
        or len(records) != len(trial.sessions) * trial.count
        or by_id.keys() != {r["id"] for r in records}
        or any(type(s) is not bool for s in by_id.values())
    ):
        raise ValueError("Expected one boolean verdict per answer")
    return [dict(row, behavior=by_id[row["id"]]) for row in records]


def main() -> None:
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    if command == "prepare":
        prepare(base, Path(params[0]), params[1:], TASKS)
    elif command == "blind":
        blind(base)
    elif command == "join":
        for row in join(base):
            print(wire(row))
    else:
        task, action, *args = params
        print(record(base, command, int(task), action, args))


if __name__ == "__main__":
    main()
