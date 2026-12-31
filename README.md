# SGEmu (Python)

This repository is a **fork** of [sinni800/sgemu](https://github.com/sinni800/sgemu) on GitHub—the upstream Shattered Galaxy server emulator (Go). This fork is a **Python 3.10+** port developed separately from that Go codebase. It runs **login** and **game** TCP servers in a **single process** with a shared in-memory login queue (no RPC).

## Architecture

- `main.py` loads `config.xml` and the static XML game data, initializes MongoDB,
  and starts both TCP servers in one asyncio process.
- `login_server/` and `game_server/` implement their client connections and
  protocol handlers.
- `core/` contains shared networking, scheduling, and packet helpers; `sg/`
  contains protocol utilities and configuration parsing.
- `data/` contains MongoDB models, static data loading, and the in-memory login
  queue. `bin/` contains the game data XML files.

The login queue is process-local and is not persisted. The RPC configuration is
retained for compatibility, but the Python servers communicate through the
shared queue rather than an RPC service.

## License and attribution

This fork's original contributions are licensed under [BSD-3-Clause](LICENSE).
See [NOTICE.md](NOTICE.md) for upstream attribution, licensing uncertainties,
and third-party material.

## Requirements

- Python 3.10+
- MongoDB (local default: `mongodb://localhost:27017/`)
- Game data XML files under `sgemu-py/bin/` (included in this tree; `main.py` falls back to `../bin` if missing)
- Development checks: pytest and Ruff, installed from `requirements-dev.txt`

## Setup

```bash
cd sgemu-py-android
python -m venv .venv
# Activate the virtual environment for your shell
python -m pip install -r requirements.txt
```

For development and tests, install the development dependencies instead:

```bash
python -m pip install -r requirements-dev.txt
```

Ensure MongoDB is running. The included `bin/` directory is used by default.
If it is absent, the program checks `../bin`:

```bash
xcopy /E /I /Y ..\bin bin
```

## Run

```bash
python main.py
```

- Login server: `127.0.0.1:3000` (from `config.xml`)
- Game server: `127.0.0.1:13010`

Point the game client at your machine (hosts file or patched client) so it connects to this login port.

## Development checks

```bash
ruff check .
ruff format --check .
python -m pytest
```

GitHub Actions runs these checks on Python 3.10 and 3.12 for pushes and pull
requests. Tests do not require a running MongoDB service.

## Limitations

- MongoDB is required to run the servers; it is not needed for the current test
  suite.
- The login queue and player/map state are in memory, so they do not provide
  multi-process coordination or durable queueing.
- The emulator implements only the game behavior present in this codebase; it
  is not a complete replacement for the original service.

## Versioning and releases

There is no separately published Python package version. Use Semantic Versioning
for tagged releases, named `vMAJOR.MINOR.PATCH` (for example, `v1.2.0`), and
record user-visible changes in the GitHub release notes.
