# Synapse for OpenCode

`synapse-opencode` connects OpenCode to a local Synapse MCP server and
adds the `synapse-code-context` skill for code navigation. The package
contains no engine, grammars, npm dependencies or installation hooks.
Tested on macOS with Synapse 0.9.2 and 0.9.3, OpenCode 2.3.0,
Node.js 26.13.0 and npm 11.20.0.

## Install from a trusted archive

Use a verified `synapse-opencode-<version>.tgz` with Node.js and npm.
You can install it offline without a source checkout or registry access.
Keep your existing Synapse CLI on PATH or explicitly install a managed
engine after adding the package. Verify the archive SHA-256 against a
trusted release record before installation. The engine requires Python
3.12 or newer and includes C#.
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
  (set -C; echo 'export { default } from "../synapse-local/node_modules/synapse-opencode/index.js";' > "$loader")
```

If you have no CLI, complete the managed setup below before restarting
OpenCode. Then check for one Synapse connection and one
`synapse-code-context` skill. The plugin uses the project directory.
It yields to an existing `synapse` entry or any local entry with the
exact command `["synapse", "serve"]`,
including disabled entries. Wrappers, absolute paths and extra arguments
under another name may create duplicates. Keep the CLI alone in those
cases. An existing skill with the same ID takes precedence independently.
Do not enable both this loader and a registry copy of the plugin.

## Optional managed engine on POSIX

Skip this step to keep using your CLI. The managed option requires
Python 3.12+ as `python3` on PATH and uv for setup. Set
`engine="$prefix/node_modules/synapse-opencode/engine.py"` after installing
the trusted archive. Run one of these commands with OpenCode stopped.

- `python3 -IBS "$engine" install --offline` uses cached wheels only.
- `python3 -IBS "$engine" install --pypi` explicitly allows uv to fetch
  wheels from PyPI. It cannot download Python or build source packages.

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
    --no-audit --no-fund --no-update-notifier synapse-opencode
```

Empty directories and npm cache entries may remain. The CLI installation
and user settings are independent.

## Build and rehearse from the repository

Set a new semantic version in `plugins/opencode/package.json` for each
new release. Keep `private: true` in the repository manifest. From the
checkout root run

```sh
python3 plugins/opencode/pack.py .ai/packages
```

The packer stages the canonical skill, runtime helpers, pin and license.
It checks the release pin format and compares the offline npm archive
with the staged file list before writing it. It refuses to overwrite a
tarball. Direct `npm pack` in the source directory omits required files.
Record the archive SHA-256 and retain the previous version. Nothing is
published.

For the isolated macOS rehearsal use Python 3.12+, Git, OpenCode,
Node.js, npm and uv. Use a fresh output directory and cache the build
dependencies, PyPI wheels for the shared pin
(`plugins/synapse/requirements.txt`) and the 0.9.0 rollback fixture,
and their dependencies before going offline. The replay checks the
staged manifest with `npm pack --dry-run` and exercises the local build.

```sh
python3 -m research.navigation.oc_04 .ai/oc05 --oc-05
```

## Cold release check with PyPI access

On macOS, use the following command only when you want to download the
pinned engine and its wheel dependencies. It starts with empty npm,
OpenCode and uv caches. Only the explicit `install --pypi` step can
connect externally. Use a fresh output directory.

```sh
python3 -m research.navigation.oc_04 .ai/oc06 --oc-06-pypi
```

The check validates the reported engine version against the shared pin
and rejects a mismatched version. It uses a disposable manifest
for offline npm dry runs.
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

Before any public release, recheck the exact name with
`npm view synapse-opencode --registry=https://registry.npmjs.org` and review
[npm naming rules](https://docs.npmjs.com/package-name-guidelines/).
An anonymous 404 does not reserve the name. Confirm maintainer rights,
authentication and the approved release workflow. Review the release
commit, repository URL, MIT license, package version, engine pin and
file inventory. The repository manifest prevents accidental publication.
Prepare the distribution manifest only in isolated staging. Repack twice
and compare the bytes. Verify the SHA-256 and npm integrity value of the
final archive and test installation, upgrade, rollback and removal with
that archive. Repeat these checks after any change, including README edits.
