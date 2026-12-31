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

## Android private evaluation build

The `android/` project packages the Python 3.10 runtime with the existing
backend using Chaquopy. It targets ARM64 Android devices (API 26+, target API
35) and is intended for private engineering evaluation. The app extracts its
included configuration and game data to app-private storage, uses SQLite for
account/player persistence, and runs the login and game servers as a
user-started foreground service. The single Start/Stop control manages both
servers; their status and selectable diagnostic logs are shown in the app.

Both listeners and the advertised server address are forced to `127.0.0.1`.
The app requests Android's socket permission to serve local TCP connections,
but makes no internet connection during normal operation. It requires no root
access, companion application, MongoDB installation, or network connectivity.
SQLite data and logs remain in app-private storage. Android may stop the service
if the user force-stops the app or the operating system terminates its process.

Build a debug APK with Java 17, Android SDK platform 35, and Gradle 8.13:

```bash
gradle --no-daemon -p android :app:assembleDebug
```

The APK is written to
`android/app/build/outputs/apk/debug/app-debug.apk`. GitHub Actions builds this
APK and publishes it as the `sgemu-android-debug` workflow artifact. Build-time
Gradle/Chaquopy dependency downloads require network access; the installed app
does not. This is a debug APK and is not configured for public release signing.
The APK includes the existing license and attribution notices alongside the
packaged evaluation data.

Redistribution questions are tracked separately in
[`LICENSING_FOLLOW_UP.md`](LICENSING_FOLLOW_UP.md); retain the existing
[`NOTICE.md`](NOTICE.md) and [`LICENSE`](LICENSE).

## Versioning and releases

There is no separately published Python package version. Use Semantic Versioning
for tagged releases, named `vMAJOR.MINOR.PATCH` (for example, `v1.2.0`), and
record user-visible changes in the GitHub release notes.
