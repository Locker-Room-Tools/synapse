# Synapse for OpenCode

`@locker-room-tools/synapse-opencode` connects OpenCode to a local Synapse MCP server and
adds the `synapse-code-context` skill for code navigation. The package
contains no engine, grammars, npm dependencies or installation hooks.
Plugin 0.2.3 targets OpenCode 2.3.0 and Synapse 0.15.0. The local
installation below was checked on Apple silicon with Node.js 26.13.0
and npm 11.20.0. The Linux workflow checks installation and offline navigation on amd64.

## Install from npm

Use OpenCode 2.3.0 with Synapse 0.15.0 on PATH. Check `synapse --version`
in the environment that starts OpenCode. For languages other than C#, run `synapse grammars install` first. Run `opencode plugin add @locker-room-tools/synapse-opencode@0.2.3` and restart OpenCode.
Check `/mcp` for one connected Synapse server and `/skills` for
`synapse-code-context`. Try a known method with `synapse_orient`, then
open the returned handle with `synapse_inspect`.

The plugin respects existing Synapse MCP entries. If you already ran
`synapse install opencode`, keep that configuration unless you want
to switch. Use only one plugin installation method. For an isolated
managed engine, follow the archive instructions below.

If you installed the former unscoped package, remove its exact entry first
with `opencode plugin remove synapse-opencode@0.2.2` or remove the matching
entry from your OpenCode configuration. Keep existing MCP settings.

## Install from a trusted archive

Use Node.js and npm. Build from a trusted checkout as described below,
or download and unpack the `synapse-opencode-public` artifact from a successful
manual OpenCode Linux workflow run on the trusted release commit.
Verify the workflow source and commit separately. In the unpacked
directory run `shasum -a 256 -c SHA256SUMS && shasum -a 512 -c SHA512SUMS`
and check the hashes against the trusted release record. Set
`archive="$PWD/locker-room-tools-synapse-opencode-0.2.3.tgz"`. Installation from the archive
works offline. Keep Synapse 0.15.0 on PATH (check `synapse --version`) or
explicitly install a managed engine after adding the package. The engine
requires Python 3.12 or newer and includes C#.
For other languages, provision the grammar cache separately.
`synapse grammars install` is an explicit download. Skip it offline.
A missing executable causes an MCP startup failure. A missing grammar
causes a navigation error identifying the language.

Close OpenCode. In a POSIX shell, set `archive` to the absolute path of
the verified tarball. Use a fresh dedicated prefix. Stop if either the
prefix or loader already exists. Keep these variables for later commands.

```sh
config="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
prefix="$config/synapse-local"
loader="$config/plugins/synapse-local.js"
install_synapse_archive() {
  npm install --prefix "$prefix" --offline --ignore-scripts --no-save \
    --no-audit --no-fund --no-update-notifier "$1"
}
mkdir -p "$config/plugins" &&
  mkdir "$prefix" &&
  install_synapse_archive "$archive" &&
  (set -C; echo 'export { default } from "../synapse-local/node_modules/@locker-room-tools/synapse-opencode/index.js";' > "$loader")
```

If you have no CLI, complete the managed setup below before restarting
OpenCode. Restart in a trusted C# project. Check for one connected `synapse`
server in `/mcp` and one `synapse-code-context` skill in `/skills`.
Ask OpenCode to find a known method with `synapse_orient`, then open
its handle with `synapse_inspect`. Check the returned file and source.
The plugin uses the project directory.
It yields to an existing `synapse` entry or any local entry with the
exact command `["synapse", "serve"]`,
including disabled entries. Wrappers, absolute paths and extra arguments
under another name may create duplicates. Keep the CLI alone in those
cases. An existing skill with the same ID takes precedence independently.
Do not enable both this loader and a registry copy of the plugin.

## Optional managed engine on POSIX

Skip this step to keep using your CLI. The managed option requires
Python 3.12+ as `python3` on PATH and uv for setup. Set
`engine="$prefix/node_modules/@locker-room-tools/synapse-opencode/engine.py"` after installing
the trusted archive. Run one of these commands with OpenCode stopped.

- `python3 -IBS "$engine" install --offline` uses cached wheels only.
- `python3 -IBS "$engine" install --pypi` explicitly allows uv to fetch
  wheels from PyPI. It cannot download Python or build source packages.

An empty npm cache works for the local archive. Offline engine setup needs
a prepared uv cache with index metadata and wheels for the pinned engine
and its dependencies matching the OS, CPU and Python version. If uv
reports a missing package, set `UV_CACHE_DIR` to a trusted writable copy
of that cache and retry `python3 -IBS "$engine" install --offline`.
Setup never switches online automatically. Use `--pypi` only with explicit
approval for network access. If you set `UV_OFFLINE=1`, it still applies.

Read the original uv error before retrying. Stop on a hash mismatch and
recheck the trusted archive, pin and cache. Do not bypass verification.
If uv is missing, install it or restore it to PATH.

Use the installed script. The checkout has no packaged pin. Setup uses
the Codex and Claude release pin and SHA-256 for the engine wheel.
Transitive wheels follow the engine's dependency constraints and are
not individually pinned. Keep the interpreter, uv and its cache trusted.
No plugin load, navigation request or npm install runs engine setup.
For an explicit grammar download with the managed Python printed by
setup, run `"$managed_python" -IB -m synapse grammars install`.

Each pin gets its own directory below
`~/.local/share/synapse/opencode/`. Repeating setup checks the receipt
and exact engine version. A mismatch stops startup. Inspect the reported
directory before moving it aside. Receipts detect drift and cannot
authenticate changes made by another process with your account access.
Existing MCP entries still win. For automatic registration the managed
runtime for this pin takes precedence over PATH. No matching runtime
means the plugin uses `synapse` on PATH. The CLI, Codex and Claude
environments stay separate.

## Update, roll back or remove

Stop OpenCode before changing files. Keep the original `archive` and set
`new_archive` to the absolute path of the verified replacement. Run
`install_synapse_archive "$new_archive"` to update or
`install_synapse_archive "$archive"` to restore the previous tarball.
For a managed engine, repeat explicit setup after changing the archive
and before restarting. Check that the reported version matches the
replacement pin. If verification fails, restore the previous archive
and run its setup with `--offline` to verify the retained runtime.
Rollback reselects the earlier pin. To delete a managed
runtime run `python3 -IBS "$engine" remove` while the matching package
is installed. Other pins are retained. Packages with the same pin share
one runtime. Restart after each change. To remove only this local
installation, verify the loader still belongs to this package, then run

```sh
rm "$loader" &&
  npm uninstall --prefix "$prefix" --offline --ignore-scripts --no-save \
    --no-audit --no-fund --no-update-notifier @locker-room-tools/synapse-opencode
```

Empty directories and npm cache entries may remain. The CLI installation
and user settings are independent.

## Build and rehearse from the repository

Set a new semantic version in `plugins/opencode/package.json` for each
new release. Keep `private: true` in the repository manifest. From the
checkout root, use a fresh destination and run

```sh
python3 plugins/opencode/pack.py --public .ai/opencode-public &&
  archive="$PWD/.ai/opencode-public/locker-room-tools-synapse-opencode-0.2.3.tgz" &&
  (cd .ai/opencode-public &&
    shasum -a 256 *.tgz > SHA256SUMS &&
    shasum -a 512 *.tgz > SHA512SUMS &&
    cat SHA256SUMS SHA512SUMS)
```

Only `--public` removes the private flag in the staged manifest. The default
build is private and uses the same filename. Keep the two outputs separate.
The packer includes the canonical skill, runtime helpers, verified pin
format and license. It checks the archive inventory and refuses to overwrite
a tarball. Direct `npm pack` in the source directory omits required files.

For the isolated macOS rehearsal use Python 3.12+, Git, OpenCode,
Node.js, npm and uv. Use a fresh output directory and cache the build
dependencies, PyPI wheels for the OpenCode pin
(`plugins/opencode/requirements.txt`) and the 0.9.0 rollback fixture,
and their dependencies before going offline. The replay checks the
staged manifest with `npm pack --dry-run` and installs the public archive.

```sh
python3 -m research.navigation.oc_04 .ai/oc05 --public --oc-05
```

## Cold release check with PyPI access

On macOS, use the following command only when you want to download the
pinned engine and its wheel dependencies. It starts with empty npm,
OpenCode and uv caches. Only the explicit `install --pypi` step can
connect externally. Use a fresh output directory.

```sh
python3 -m research.navigation.oc_04 .ai/oc06 --public --oc-06-pypi &&
  cmp "$archive" .ai/oc06/locker-room-tools-synapse-opencode-0.2.3.tgz
```

The check validates the reported engine version against the OpenCode pin
and rejects a mismatched version. It runs an offline npm publication dry run
on the same tarball.
It also checks offline reinstallation, CLI coexistence, rollback and removal.
Offline setup requires a populated uv cache. The engine wheel is pinned,
but dependency versions can change between cold installations.
This rehearsal does not check registry ownership or publication rights.

## Linux CI and release review

From the checkout root, run the same commands as the dedicated Linux
workflow. The build downloads tool images, system packages, OpenCode
2.3.0 and wheels from PyPI. It verifies the host archive and engine pin.
The test runs as an unprivileged user with no external network, checkout
mount, registry credentials or host settings. It explicitly selects the
offline engine installer using wheels staged in the image.

```sh
docker build -f research/navigation/oc_07.Dockerfile -t synapse-oc07:local .
docker run --rm --init --network=none --cap-drop=ALL \
  --security-opt=no-new-privileges synapse-oc07:local
```

Manual runs retain the tested public archive and both checksums as
a workflow artifact. Pull requests run the checks without uploading.

## Separate npm publication review

Before any npm release, recheck the exact name with
`npm view @locker-room-tools/synapse-opencode --registry=https://registry.npmjs.org` and review
[npm naming rules](https://docs.npmjs.com/package-name-guidelines/).
An anonymous 404 does not reserve the name. Confirm maintainer rights,
authentication and the approved release workflow. Review the release
commit, repository URL, MIT license, package version, engine pin and
file inventory. The repository manifest prevents accidental publication.
Record the verified hashes with the release commit outside the archive.
Run the following offline check on the exact artifact and compare its
integrity field with the SHA-512 digest encoded in base64.

```sh
npm publish "$archive" --dry-run --offline --ignore-scripts --json \
  --registry=http://127.0.0.1:1
openssl dgst -sha512 -binary "$archive" | openssl base64 -A
```

Registry access, name availability, maintainer permissions and approval
for publication remain separate release gates. After explicit approval
only, the maintainer command is
`npm publish "$archive" --access public --ignore-scripts --registry=https://registry.npmjs.org`.
The plugin workflow never runs it. Recheck the archive after any change,
including README edits. Keep the last known good tarball for rollback.
