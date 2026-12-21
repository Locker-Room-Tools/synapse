# 0.9 cycle 96 · Capability and readiness

**Keep the probe small and state what it skipped.** The
[doctor check](../../src/synapse/cli/doctor.py) and project setup
now report the following when a fresh server advertises verification.

> Fresh server advertises structural navigation and verified call paths. No path tested.

The first sentence from [cycle 83](NATIVE-0.9-83.md) identifies
the fresh process and both capabilities. Shortening it to a statement
about verified paths alone would lose the process or structural scope.
The added 16 characters, including the space, describe the missing
check without diagnosing a failure. This is a wording decision.
The replay did not measure user comprehension.

The probe initializes a server, lists tools and requests orientation.
It has no caller and target to test. No path request, MSBuild
evaluation, restore or trust grant was added. The structural message,
check name, statuses and generic fallback remain unchanged.
[Unit tests](../../tests/cli/test_doctor.py) cover both recognized
handshakes with and without an appended update notice.

## Installed comparison

The [driver](native96.py) ran the same ordered cases with two offline
wheels. It checked doctor in JSON and text before each session and
again after both trusted, restored sessions. Separate clients read the
handshake, listed the two tools and requested the [cycle 95
paths](NATIVE-0.9-95.md#installed-navigation). The linked and local
builds passed independent compile checks in disposable copies.

| C# project | Fresh server | Independent path evidence |
| --- | --- | --- |
| Restored, trusted, linked sibling | Verification advertised | Description failed. Local and Hidden returned unavailable in six samples. No project handle for Query. |
| Local source, trusted, no restore | Structural | All three structural paths found. Restore assets stayed absent. |
| Local source, restored, no grant | Structural | All three structural paths found, including the excluded caller. |
| Local source, restored, trusted | Verification advertised | Local and ReadPoint verified in one generation. Hidden returned outside-build for the start. |

All 12 doctor invocations per wheel exited zero. All eight JSON
checks were healthy in each report. Only the verification message
changed. The handshake hashes, check names and statuses, selected
paths and added file names matched after normalizing generation IDs
and the added sentence. Neither doctor output included PointFact.cs.
The [server instructions](../../src/synapse/mcp/instructions.py)
already describe stale and unavailable paths.

Each doctor pair preserved file contents and membership under
backends. The two verified-capable sessions each left the same seven
generated files under obj/Debug/net11.0, including in the failed
linked case. The controls left no new files. Snapshots do not detect
temporary writes. These results cover one macOS arm64 host, shared
polling, .NET SDK 11.0.100 and fixed probes.

The [Go installation replay](native82.py) also passed on a clean
Codex install and a local upgrade from v0.8.0. Each retained the
structural message without a helper or grant and reported the new
message with both present. The verified site survived an edit in
each installation. These runs used isolated homes and the existing
[cycle 83 fixtures](NATIVE-0.9-83.md#reproduction).

The full `tests` and `research/navigation` run passed 3,366 tests
with 20 skips and one AnyIO pytest deprecation warning. Ruff and
strict mypy passed on the changed Python files. The Go replay uses
the existing offline tiktoken 0.14.0 environment.

[Cycle 97](NATIVE-0.9-97.md)
compared the current package with the five-family regression set.

## Reproduction

Use the [cycle 95 inputs](NATIVE-0.9-95.md#reproduction). Both
development wheels carry version 0.8.0. Their SHA-256 digests are
`3651fa080cbd34e41ef111ca1ee96195f4d28901b2e6c9776328bc2f8dc5ae8c`
before and
`26597f4ec9682e7943e67d9ae34b38172c54d6962a68c81c8737d950e97a4613`
after. Only cli/doctor.py and the wheel RECORD differ. The commands
reconstruct the previous wheel from a temporary source copy, check
the inputs and leave both private host directories for inspection.

```sh
(
set -eu
umask 077
b=$(mktemp -d /private/tmp/doctor96.XXXXXX)
logs="$b"
echo "$b"
inputs="$b/inputs"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1
export DOTNET_NOLOGO=1 MSBUILDDISABLENODEREUSE=1
mkdir "$b/source"
cp -R src pyproject.toml README.md LICENSE "$b/source/"
.venv/bin/python - "$b/source/src/synapse/cli/doctor.py" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
s = p.read_text()
a = s.index("            if instructions.startswith(VERIFIED_PATH_INSTRUCTIONS):")
z = s.index('        checks.append(DoctorCheck("server_instructions"', a)
p.write_text(s[:a] + '''            navigation = "structural navigation"
            if instructions.startswith(VERIFIED_PATH_INSTRUCTIONS):
                navigation += " and verified call paths"
            message = f"Fresh server advertises {navigation}."
''' + s[z:])
PY
uv build "$b/source" --offline --wheel --out-dir "$b/baseline"
shasum -a 256 "$b"/baseline/*.whl
mkdir -p "$inputs/wheels"
cp "$b"/baseline/*.whl "$inputs/wheels/"
shasum -a 256 "$inputs"/wheels/*.whl
uv pip install --offline --link-mode=copy --target "$b/resolved" --python .venv/bin/python "$inputs"/wheels/*.whl
cp -R "$(.venv/bin/python -c 'from tree_sitter_language_pack import cache_dir; print(cache_dir())')" "$inputs/grammars"
mkdir -p "$inputs/synapse" "$inputs/nuget"
git archive 7e2f74c0783c11e92b8efb7e1f84a8759e25e001 | tar -xf - -C "$inputs/synapse"
dotnet build backends/roslyn-project -c Release --artifacts-path "$b/out" --source "$inputs/nuget" -warnaserror
cp -R "$b/out/bin/RoslynProject/release" "$inputs/csharp"
.venv/bin/python - "$b" <<'PY'
import json,shutil,sys
from pathlib import Path
base=Path(sys.argv[1])
assets=json.loads((base/"out/obj/RoslynProject/project.assets.json").read_bytes())
(cache,)=assets["packageFolders"]
for name, meta in assets["libraries"].items():
    archive=name.lower().replace("/",".")+".nupkg"
    shutil.copyfile(Path(cache)/meta["path"]/archive,base/"inputs/nuget"/archive)
PY
.venv/bin/python -I research/navigation/pack91.py prepare "$b"
mkdir -p "$b/research/navigation"
cp research/navigation/native93.py research/navigation/native94.py research/navigation/native95.py "$b/research/navigation/"
sh research/navigation/host91.sh "$b" before native96 > "$logs/before.log" 2> "$logs/before.err"
.venv/bin/python -I research/navigation/pack91.py check "$b"
mv "$b/approved.json" "$b/before.json"
mv "$inputs"/wheels/*synapse*.whl "$b/"
uv build --offline --wheel --out-dir "$b/candidate"
cp "$b"/candidate/*.whl "$inputs/wheels/"
shasum -a 256 "$inputs"/wheels/*synapse*.whl
.venv/bin/python - "$b" <<'PY'
import json,sys,zipfile
from pathlib import Path
base=Path(sys.argv[1])
sys.path.insert(0,str(base))
from pack91 import inventory
old=json.loads((base/"before.json").read_text())
new=inventory(base/"inputs")
(wheel,)= [p for p in new if new[p]!=old.get(p)]
assert old.keys()==new.keys() and wheel.endswith(".whl")
with zipfile.ZipFile(base/Path(wheel).name) as a, zipfile.ZipFile(base/"inputs"/wheel) as b:
    assert a.namelist()==b.namelist()
    changes=[p for p in a.namelist() if a.read(p)!=b.read(p)]
    print(changes)
    assert [p for p in changes if not p.endswith(".dist-info/RECORD")]==["synapse/cli/doctor.py"]
(base/"approved.json").write_text(json.dumps(new,sort_keys=True,indent=1))
PY
sh research/navigation/host91.sh "$b" after native96 > "$logs/after.log" 2> "$logs/after.err"
for arm in before after; do
  sed -E 's/^verified [0-9a-f]+ /verified /;s/ No path tested\.$//' "$logs/$arm.log" > "$logs/$arm.normalized"
done
diff -u "$logs/before.normalized" "$logs/after.normalized"
.venv/bin/python -I research/navigation/pack91.py check "$b"
grep -E '^(case|message|withheld|verified|structural)' "$logs/after.log"
)
```
