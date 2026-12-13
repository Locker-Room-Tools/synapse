"""Measure the cost of choosing the first orientation on frozen RC5 indexes."""

import json
import sys
from contextlib import ExitStack
from pathlib import Path

from research.benchmarks.measure68 import source_lines
from research.benchmarks.trial import wire
from research.benchmarks.trial56 import load
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import assign, gateway, prepare

TASKS = (
    (
        "click",
        "resolve_command get_command Group core.py",
        "A Click group fails to find a subcommand on its first lookup. Trace the retry "
        "in the resolver. Cite the initial lookup and the second lookup in order. "
        "What enables the retry and what name does it use?",
        (("core.py", 1952), ("core.py", 1958)),
    ),
    (
        "uuid@v1.6.0",
        "UnmarshalText ParseBytes NullUUID marshal.go null.go",
        "Assess a change to the UUID byte parser for text unmarshalling. Cite its calls "
        "in the plain UUID and nullable UUID receivers in order. On a parse failure "
        "which fields or values change, and what does each method return?",
        (("marshal.go", 18), ("null.go", 90)),
    ),
    (
        "http-1.5.0",
        "HeaderValue from_bytes try_from_generic is_valid to_str is_visible_ascii",
        "Trace HeaderValue construction from a byte slice and later conversion to a borrowed "
        "string. Cite the constructor call to the shared helper, the helper's byte check "
        "and the string conversion's byte check. How does each stage treat 0x80 and tab?",
        (("src/header/value.rs", 152), ("src/header/value.rs", 219), ("src/header/value.rs", 249)),
    ),
    (
        "serilog-4.2.0",
        "Logger.cs IsEnabled Write NoPropertyValues",
        "Trace the concrete core logger's Write overload taking only level and message "
        "template. Cite the enablement call then the forwarding call. What minimums "
        "must the level satisfy and what property values are forwarded?",
        (("src/Serilog/Core/Logger.cs", 192), ("src/Serilog/Core/Logger.cs", 194)),
    ),
    (
        "httpx",
        "raise_for_status is_success Response _status_codes.py",
        "Trace how Response.raise_for_status decides success. Cite its success check, "
        "the property delegation and the numeric test in order. What range succeeds, "
        "what is returned and what happens first if no request is attached?",
        (("_models.py", 805), ("_models.py", 736), ("_status_codes.py", 57)),
    ),
    (
        "pflag@v1.0.10",
        "CountVarP countValue Set count.go NoOptDefVal",
        "Trace how a count flag without a value increments its counter. Cite the "
        "FlagSet method's assignment of the implicit value and the increment statement "
        "in its setter. What string connects them and what happens for explicit 5?",
        (("count.go", 57), ("count.go", 16)),
    ),
    (
        "base64-0.22.1",
        "decode_slice decode_slice_unchecked internal_decode engine/mod.rs",
        "Compare the checked and unchecked Engine methods decoding into caller buffers. "
        "Cite the internal decode call in each, checked first. What happens for a short "
        "output buffer, and how does the unchecked method handle an actual decode error?",
        (("src/engine/mod.rs", 367), ("src/engine/mod.rs", 403)),
    ),
    (
        "nodatime-3.2.2",
        "FromUnixTimeMilliseconds FromMilliseconds Duration Instant.cs",
        "Trace construction of an Instant from Unix milliseconds into the long integer "
        "Duration factory. Cite the range check, the factory call and the Duration "
        "constructor call. What bounds are checked by Instant, and which two unit "
        "constants end the constructor arguments?",
        (
            ("src/NodaTime/Instant.cs", 638),
            ("src/NodaTime/Instant.cs", 639),
            ("src/NodaTime/Duration.cs", 1024),
        ),
    ),
)


def experiment(stack: ExitStack) -> Trial:
    server = gateway(stack)

    def arm(session: str, task: int) -> str:
        return "fixed" if assign(session, task) == "rc4" else "free"

    def reply(case: Row, group: str, task: int, action: str, args: list[str]) -> str:
        if action == "show":
            setup = json.loads(server.reply(case, "candidate", task, "setup", []))
            if group == "fixed":
                setup["required_terms"] = case["terms"]
            return wire(setup)
        return server.reply(case, "candidate", task, action, args)

    return Trial("abcd", len(TASKS), reply, routes_only=True, assign=arm)


def nested_lines(page: Row) -> int:
    """Count verbatim source slices contained in a larger slice in the same reply."""
    total = 0
    for symbol in page.get("symbols", []):
        src = symbol.get("src", {})
        if not src.get("text"):
            continue
        first, last = src["lines"]
        for other in page["symbols"]:
            parent = other.get("src", {})
            if other["f"] != symbol["f"] or not parent.get("text"):
                continue
            start, end = parent["lines"]
            if (
                start <= first
                and last <= end
                and end - start > last - first
                and src["text"] in parent["text"]
            ):
                total += last - first + 1
                break
    return total


def analyze(base: Path, row: Row) -> Row:
    task = row["task"]
    project, terms, _, sites = TASKS[task - 1]
    actions = load(base / str(task) / row["session"])[1:-1]
    if not actions or actions[0]["action"] != "orient":
        raise ValueError("Missing initial orientation")
    query = json.loads(actions[0]["args"][0])
    if row["arm"] == "fixed" and query != {"terms": terms.split()}:
        raise ValueError("Changed fixed orientation")
    seen: set[tuple[str, int]] = set()
    repeated = nested = new_targets = 0
    prior = ""
    complete = None
    for i, action in enumerate(actions, 1):
        page = json.loads(action["reply"])
        if action["action"] == "orient" and 1 < i < len(actions):
            following = actions[i]
            if following["action"] == "inspect":
                handles = json.loads(following["args"][0]).get("symbols", [])
                new_targets += sum(
                    h.startswith("s_") and h in action["reply"] and h not in prior
                    for h in handles
                    if isinstance(h, str)
                )
        prior += action["reply"]
        nested += nested_lines(page)
        visible = source_lines(page)
        repeated += len(visible & seen)
        seen.update(visible)
        if complete is None and seen.issuperset(sites):
            complete = i
    return dict(
        **row,
        project=project,
        query=query,
        calls=len(actions),
        repeated=repeated,
        nested=nested,
        new_targets=new_targets,
        visible=len(seen.intersection(sites)),
        after_sites=len(actions) - complete if complete else None,
    )


def main() -> None:
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    with ExitStack() as stack:
        trial = experiment(stack)
        if command == "prepare":
            prepare(base, json.loads(Path(params[0]).read_text()), TASKS)
        elif command == "blind":
            blind(base, trial)
        elif command == "join":
            for row in join(base, trial):
                print(wire(analyze(base, row)))
        else:
            task, action, *args = params
            print(record(base, command, int(task), action, args, trial))


if __name__ == "__main__":
    main()
