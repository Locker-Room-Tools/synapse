"""0.9 cycle 8. Test compact arity and focus wording with fixed global guidance."""

import json
from contextlib import ExitStack

from research.benchmarks import guidance05, guidance07
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial
from research.benchmarks.trial68 import assign
from research.benchmarks.trial71 import Questions

ORIGINAL = """Prefer mode=compact for 2-3 known symbols after a path miss or to verify source
and relations."""
GUIDE = """Prefer mode=compact for 2-3 known symbols only (omit focus)
after a path miss or to verify source and relations."""
SINKS = "src/Serilog/Core/Sinks/"
TASKS: Questions = (
    (
        "uuid@v1.6.0",
        (),
        "Compare NewMD5 and NewSHA1 through NewHash. Which hash and version does each "
        "pass, in what order are namespace and data hashed, and which bits of the "
        "result hold the version? Cite both delegations in that order and the "
        "version assignment.",
        (("hash.go", 50), ("hash.go", 58), ("hash.go", 40)),
    ),
    (
        "click",
        (),
        "Trace resolve_color_default into get_current_context. What happens for explicit "
        "False, for no preference with an active context, and for no preference with "
        "an empty stack? Explain how the last case avoids an exception. Cite the "
        "context lookup call and the context helper's final None return, in order.",
        (("globals.py", 62), ("globals.py", 41)),
    ),
    (
        "pflag@v1.0.10",
        (),
        "Trace FlagSet.GetCount via getFlagType to countConv for an existing count "
        "flag whose string is malformed. What parser is used and how does its error "
        "reach the public result? Cite the getFlagType call, callback invocation, "
        "parser call and GetCount error return, in order.",
        (("count.go", 40), ("flag.go", 417), ("count.go", 31), ("count.go", 42)),
    ),
    (
        "serilog-4.2.0",
        (),
        "Compare the Emit gates in ConditionalSink and RestrictedSink. For a non-null "
        "event, what must happen for each to forward it, does equality with the "
        "minimum qualify, and which receiver gets it? Cite each forwarding call "
        "in the order above.",
        ((SINKS + "ConditionalSink.cs", 34), (SINKS + "RestrictedSink.cs", 38)),
    ),
    (
        "httpx",
        (("_models.py", 67), ("_models.py", 74)),
        "Compare the supplied header key and value normalizers. How do they handle "
        "bytes, what encoding do they use for strings by default and with an override, "
        "and what happens to an integer value? Cite the key and value encoding lines.",
        (("_models.py", 71), ("_models.py", 82)),
    ),
    (
        "click",
        (("utils.py", 419),),
        "In the supplied filename formatter, trace the shorten=True bytes path. "
        "Which transformation comes first, which encoding and error policy are used, "
        "and is the surrogateescape branch taken? Cite the shortening and bytes decode.",
        (("utils.py", 447), ("utils.py", 452)),
    ),
    (
        "click",
        (("exceptions.py", 41), ("exceptions.py", 54)),
        "Use the parent and class peer information for these two methods. Name the "
        "shared parent and its string conversion peer, and explain how the cached "
        "color setting reaches display. Cite the cache assignment then the color "
        "keyword argument.",
        (("exceptions.py", 45), ("exceptions.py", 61)),
    ),
    (
        "uuid@v1.6.0",
        (("marshal.go", 17), ("marshal.go", 32)),
        "Compare the shown text and binary unmarshal methods. When does each update "
        "the receiver, and can a text parse error or a 15-byte binary input change it? "
        "Cite the two receiver writes, text then binary.",
        (("marshal.go", 22), ("marshal.go", 36)),
    ),
)


def experiment(stack: ExitStack) -> Trial:
    baseline = guidance07.experiment(stack)

    def arm(session: str, task: int) -> str:
        return "A" if assign(session, task) == "rc4" else "C"

    def reply(case: Row, group: str, task: int, action: str, args: list[str]) -> str:
        if action != "show":
            return baseline.reply(case, "A", task, action, args)
        setup = case if task == 8 else case | {"handles": []}
        page = json.loads(baseline.reply(setup, "A", task, action, args))
        if case["handles"] and task != 8:
            page["handles"] = case["handles"]
        (tool,) = (t for t in page["tools"] if t["name"] == "synapse_inspect")
        if tool["description"].count(ORIGINAL) != 1:
            raise ValueError("Unexpected baseline description")
        if group == "C":
            tool["description"] = tool["description"].replace(ORIGINAL, GUIDE)
        return wire(page)

    return Trial("abcd", len(TASKS), reply, routes_only=True, assign=arm)


if __name__ == "__main__":
    guidance05.main(TASKS, experiment)
