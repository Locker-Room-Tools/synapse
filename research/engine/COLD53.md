# Cycle 53 · Cold builds on four larger inputs

Measure full exported repositories including tests and examples under
normal ignore rules. Each cold build uses a fresh process, an empty
data directory and the same installed grammars. This measures a cold
index on a machine with a warm filesystem cache. Python 3.14.4 on
macOS arm64, hash seed zero. A uses cycle 52 (`5f50f92`), B uses
writer 41 (`e990320`). Run ABBA BAAB in project order.

| Project | Archive revision | Files | Symbols |
| --- | --- | ---: | ---: |
| tokio-rs/tokio | `33148bdf2273618f39f051b86594318b86b8965d` | 813 | 16,519 |
| clap-rs/clap | `275db34ea9ac56b0f07bba784ab77a535bb492cc` | 415 | 7,548 |
| prometheus/client_golang | `ed651d34a6b2756e42804df42e3d42cb94ee3b14` | 169 | 4,421 |
| scriban/scriban | `b11a804be2d464c821bbc763e1994057105005f1` | 222 | 5,830 |

## Method

Extract only regular files from each trusted archive. Pass the
extracted root as the argument below and point `source` at each
revision's package source directory. Use [the existing cold driver](cold51.py)
without profiling. Record peak process RSS in bytes on macOS and the
main SQLite file size after indexing. This excludes sidecars. Repeat
in a new process for each observation.

```sh
PYTHONHASHSEED=0 PYTHONPATH="$source:$PWD" python - "$root" <<'PY'
import os, resource, sys, tempfile
from pathlib import Path
from research.engine.cold51 import run
from synapse.core.workspace import db_file_path
root = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(SYNAPSE_DATA_DIR=tmp, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
    print(run(root, False), resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
          db_file_path(root).stat().st_size)
PY
```

## Results

Four observations per revision. Timings and peak RSS are medians.
The host also ran navigation replays, and part of the Tokio run
overlapped the end of the test suite. Tokio baseline wall time
ranged from 6.49 to 32.05 seconds. CPU time varied too. These
observations are insufficient for a speed claim in either direction.

| Project | Wall ms A → B | CPU ms A → B | Peak RSS MiB A → B | SQLite KiB A → B |
| --- | ---: | ---: | ---: | ---: |
| Tokio | 12,292 → 8,880 | 7,022 → 6,732 | 81.6 → 81.4 | 57,748 → 58,004 |
| Clap | 3,029 → 3,078 | 2,858 → 2,941 | 104.3 → 106.9 | 37,608 → 37,632 |
| Prometheus Go client | 1,386 → 1,363 | 1,293 → 1,276 | 68.9 → 67.5 | 20,608 → 20,644 |
| Scriban | 2,924 → 2,918 | 2,797 → 2,777 | 90.4 → 92.6 | 44,284 → 44,272 |

All file and symbol counts matched. The largest SQLite increase was
256 KiB on Tokio (+0.44%). Peak RSS medians changed by at most
2.6 MiB. CPU ranges overlapped on every project. Clap had the largest
median increase (+2.9%). Repeat on a quiet machine before assigning
a regression to any particular resolver.

## Repeating Tokio

Reversing the run order to BAAB ABBA after the test suite finished
changed the direction of the timing result. Median CPU time went
from 4,662 to 5,025 ms (+7.8%) and wall time from 4,941 to 5,388 ms.
CPU ranges were 4,231–4,773 and 4,632–6,510 ms respectively. The
database sizes repeated exactly and peak RSS medians were 85.3
and 84.9 MiB. Check Tokio first on an isolated runner. Hold grammar
binaries, power settings and the filesystem cache policy fixed.

One additional profile per arm with `run(root, True)` provides a
specific lead. Both parsed 813 Rust modules. Calls to `_safe` rose
from 28,373 to 69,741. Calls to `rust_targets` rose from 180 to
375 and `_expand` ran 6,565 times in B. Profiled cumulative CPU in
`rust_module` went from 1.97 to 2.15 s. Profiling adds per-call
overhead. Next count distinct nodes tested by `_safe` and measure
a per-file memo of ancestor eligibility against unprofiled builds
with identical graph and dependency hashes.
