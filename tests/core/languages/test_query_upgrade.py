"""A running extractor must keep its package's queries across an in-place upgrade."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import synapse
from synapse.core.indexing import reference_extraction_fingerprint

_PROBE = """
import json
import sys
from pathlib import Path

from synapse.core.indexing import parse_source, reference_extraction_fingerprint

if sys.argv[1] == "upgrade":
    queries = Path("synapse/queries/python")
    (queries / "symbols.scm").write_text(
        "(class_definition name: (identifier) @name) @definition.class", encoding="utf-8"
    )
    (queries / "references.scm").write_text("(comment) @reference", encoding="utf-8")

parsed = parse_source(Path("palette.py"), "python", b"class Palette:\\n    RED = make_color()\\n")
print(json.dumps({
    "names": [symbol.name for symbol in parsed.symbols],
    "references": [ref.name for ref in parsed.references],
    "fingerprint": reference_extraction_fingerprint(),
}))
"""


@pytest.mark.slow
def test_running_extractor_keeps_queries_after_in_place_upgrade(tmp_path: Path) -> None:
    shutil.copytree(
        Path(synapse.__file__).parent,
        tmp_path / "synapse",
        ignore=shutil.ignore_patterns("__pycache__"),
    )

    def probe(action: str) -> dict[str, object]:
        result = subprocess.run(
            [sys.executable, "-c", _PROBE, action],
            cwd=tmp_path,
            check=True,
            text=True,
            capture_output=True,
            timeout=30,
        )
        return dict(json.loads(result.stdout))

    running = probe("upgrade")
    restarted = probe("restart")
    assert running == {
        "names": ["Palette", "RED"],
        "references": ["make_color"],
        "fingerprint": reference_extraction_fingerprint(),
    }
    assert restarted["names"] == ["Palette"]
    assert restarted["references"] == []
    assert restarted["fingerprint"] != running["fingerprint"]
