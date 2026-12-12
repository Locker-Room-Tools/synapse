"""Emit the same-file probe's candidate coordinates for an independent TS audit."""

import json
import sys
from collections import Counter
from pathlib import Path

from research.registrations import scan_registrations
from synapse.core.indexing import parse_source
from synapse.core.models import SymbolKind


def candidates(root: Path) -> dict[str, object]:
    counts: Counter[str] = Counter()
    sites: list[dict[str, str | int]] = []
    for path in sorted((root / "src").rglob("*.ts")):
        source = path.read_bytes()
        if b"registerSingleton(" not in source:
            continue
        counts["files"] += 1
        for symbol in parse_source(path, "typescript", source, root).symbols:
            if symbol.kind != SymbolKind.CLASS:
                continue
            probe = scan_registrations(symbol, source)
            counts[probe.status] += 1
            counts["omitted"] += probe.omitted
            for site in probe.sites:
                sites.append(
                    {
                        "file": site.file,
                        "line": site.argument_line,
                        "column": site.argument_byte_column,
                        "name": symbol.name,
                        "start": symbol.start_line,
                        "end": symbol.end_line,
                    }
                )
    return {"counts": counts, "sites": sites}


if __name__ == "__main__":
    print(json.dumps(candidates(Path(sys.argv[1]).resolve())))
