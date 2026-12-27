# Local Packaging and Console Scripts

Shift 02 adds local, offline packaging. Nothing is uploaded or published to any
index, and no third-party build dependency is required.

## Entry points

The module entry point remains:

```text
python3.12 -m memengine.cli ...
```

An installed wheel also provides two console scripts:

| Script | Entry point | Behavior |
| --- | --- | --- |
| `squirrel` | `memengine.cli:console_main` | Same CLI as `python3.12 -m memengine.cli`; `squirrel --version` prints `squirrel 0.1`. |
| `squirrel-mcp` | `memengine.cli:mcp_console_main` | Prepends the `mcp-bridge` subcommand to its arguments; options are the bridge options. |

Examples after a local install:

```sh
squirrel --workspace "$WS" init --project invoice_demo
squirrel --workspace "$WS" status
squirrel --workspace "$WS" export /path/outside/workspace/backup.sqbackup
squirrel --workspace "$WS" delete --source old-note --yes
squirrel --workspace "$NEW_WS" restore /path/outside/workspace/backup.sqbackup
squirrel verify /path/outside/workspace/backup.sqbackup

# Equivalent to: python3.12 -m memengine.cli --workspace "$WS" mcp-bridge --as agent --permissions read
squirrel-mcp --workspace "$WS" --as agent --permissions read
```

`squirrel-mcp` does not accept `--json`; stdout is JSON-RPC only, same as
`mcp-bridge`. `squirrel-mcp --help` prints the bridge help. See
[AGENT_CONNECTIVITY.md](AGENT_CONNECTIVITY.md) and
[CLI_REFERENCE.md](CLI_REFERENCE.md) for bridge/tool details.

## Metadata and dependency-free build backend

`pyproject.toml` declares:

```toml
[build-system]
requires = []
build-backend = "squirrel_build"
backend-path = ["tools"]

[project]
name = "project-squirel"
version = "0.0.1"
requires-python = ">=3.11"
dependencies = []

[project.scripts]
squirrel = "memengine.cli:console_main"
squirrel-mcp = "memengine.cli:mcp_console_main"
```

`tools/squirrel_build.py` is a small PEP 517 backend using only the Python
standard library (`tomllib`, `zipfile`, `tarfile`, `hashlib`). It implements
metadata preparation plus wheel and sdist builds; no setuptools, wheel package,
hatch, build, or network access is needed. The wheel is pure Python
(`py3-none-any`), contains every `memengine/**/*.py` module and
`*.dist-info/{METADATA,WHEEL,entry_points.txt,top_level.txt,RECORD}`, and has
verified SHA-256 `RECORD` entries.

The package declares no runtime dependencies. Existing repository Python
modules remain the implementation; packaging only copies them and adds the two
console script entry points.

## Build a wheel locally (offline)

From the worktree root with Python 3.12:

```sh
python3.12 -m pip wheel \
  --no-deps --no-build-isolation --no-cache-dir --no-index \
  --wheel-dir /tmp/squirrel-dist .
```

Output:

```text
Processing /.../opencode-product-shift-02
  Preparing metadata (pyproject.toml): finished with status 'done'
  Building wheel for project-squirel (pyproject.toml): finished with status 'done'
  Created wheel for project-squirel: filename=project_squirel-0.0.1-py3-none-any.whl
Successfully built project-squirel
```

`--no-deps` and `--no-index` prevent any dependency resolution/download;
`--no-build-isolation` uses the stdlib backend from the checkout. `--no-cache-dir`
avoids leaving wheel-cache entries in the user's home. The flags are all
optional in an offline environment but make the operation deterministic and
explicit.

Build an sdist through the backend if needed:

```sh
python3.12 -c 'import sys; sys.path.insert(0, "tools"); import squirrel_build; print(squirrel_build.build_sdist("/tmp/squirrel-dist"))'
```

The sdist contains `pyproject.toml`, `README.md`, `tools/squirrel_build.py` and
all `memengine/**/*.py` files (no `__pycache__`/`.pyc`), and can itself be used
as the input to the same offline `pip wheel` command.

## Install locally without touching a system environment

The reference environment has pip but no setuptools and `python3.12 -m venv`
fails during ensurepip here, so the verified install path is pip's `--target`
into a disposable directory:

```sh
SITE="$(mktemp -d)/site"
python3.12 -m pip install --no-deps --no-index --disable-pip-version-check \
  --no-compile --target "$SITE" /tmp/squirrel-dist/project_squirel-0.0.1-py3-none-any.whl
export PYTHONPATH="$SITE"
"$SITE/bin/squirrel" --version        # squirrel 0.1
"$SITE/bin/squirrel" --help
```

Run the installed scripts from outside the checkout (or with `--target`'s
`bin` on `PATH` and `PYTHONPATH=$SITE`) so the installed copy is imported
rather than the source tree. If you have a working virtual environment or
`pipx` in another environment, a normal local `pip install
/tmp/squirrel-dist/project_squirel-0.0.1-py3-none-any.whl` with `--no-deps
--no-index` works the same way; it was not required to validate this shift.

Generation/install commands never publish. Release publication, signing,
license selection and distribution are owner decisions; the repository
`.gitignore` ignores `dist/`, `build/`, `*.whl` and `*.tar.gz` so local build
output is not committed.

## Tests and evidence

`tests/test_product_packaging.py` (2 tests):

- builds the wheel offline with pip, validates members, metadata, entry points
  and every `RECORD` digest/size, installs it with `--target`, imports it from
  the installed directory, and runs the real `squirrel` and `squirrel-mcp`
  scripts (`--version`, help, `init`, `remember`, `status`).
- builds the sdist through the backend, checks completeness/no bytecode, and
  rebuilds a valid wheel from that sdist offline.

`tests/test_product_lifecycle.py` exercises the lifecycle commands end to end
(delete permissions/confirmation/tombstone/retain, export/backup/verify/restore
round trip, overwrite/git/symlink/non-empty target refusals, tampered and
corrupt bundles). `tests/test_product_status_api.py` tests the public
`Service.visibility_counts` API directly.
