"""0.9 cycle 7. Hold global guidance constant within a fresh solver session."""

import json
from contextlib import ExitStack

from research.benchmarks import guidance05, trial79
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial
from research.benchmarks.trial71 import Questions
from synapse.cli.adapters import global_snippet

ORIGINAL = """Treat returned source as read:
afterwards, use grep or file reads only to close a named partial/missing facet — an
exact text match, or an unindexed gap the coverage block reports — never to repeat the
whole investigation."""
GUIDE = """Stop once the evidence answers every requested part.
Otherwise name the gap and fetch only what is missing. Treat shown source as read.
Use grep or file reads only for exact text or unindexed gaps."""
GLOBAL = global_snippet().strip()
assert GLOBAL.count(ORIGINAL) == 1
TASKS: Questions = (
    trial79.TASKS[3],
    (
        "pflag@v1.0.10",
        (),
        "Trace FlagSet.GetBool on an existing flag of the wrong type. What type does it "
        "request, how does the helper report the mismatch, is conversion attempted and "
        "what does the caller return? Cite the helper call, mismatch error construction "
        "and caller error return in that order.",
        (("bool.go", 40), ("flag.go", 412), ("bool.go", 42)),
    ),
    (
        "click",
        (),
        "Compare get_binary_stream and get_text_stream. If the name is unknown what "
        "exception does each raise? For valid names what arguments reach each opener, "
        "including the text defaults? Cite the two successful opener calls, binary then text.",
        (("utils.py", 346), ("utils.py", 367)),
    ),
    (
        "httpx",
        (),
        "Trace Response.is_redirect through its status helper and compare it with "
        "Response.has_redirect_location. For 304 with a Location header, and 302 without "
        "one, what does each report and why? Cite the delegation, helper range check "
        "and Location membership check in that order.",
        (("_models.py", 748), ("_status_codes.py", 64), ("_models.py", 791)),
    ),
    guidance05.TASKS[5],
    (
        "httpx",
        (("_models.py", 876),),
        "Trace Response.read with and without cached content. What is cached, and what "
        "step expression does the byte iterator use on the cached branch when given an "
        "empty body and no chunk size? Does that branch yield anything then? Cite the "
        "cache assignment followed by the iterator's range loop.",
        (("_models.py", 881), ("_models.py", 891)),
    ),
)


def experiment(stack: ExitStack) -> Trial:
    baseline = guidance05.experiment(stack)

    def reply(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
        raw = baseline.reply(case, "A", task, action, args)
        if action != "show":
            return raw
        snippet = GLOBAL if arm == "A" else GLOBAL.replace(ORIGINAL, GUIDE)
        return wire({"global_instructions": snippet, **json.loads(raw)})

    return Trial(
        "abcd", len(TASKS), reply, routes_only=True, assign=lambda s, t: "A" if s in "ad" else "B"
    )


if __name__ == "__main__":
    guidance05.main(TASKS, experiment)
