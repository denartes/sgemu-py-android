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
servers; their status and selectable server logs are shown in the app.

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

## Protocol diagnostics

Capture is opt-in and separate from ordinary server logs. On Android, select
`metadata`, `fields`, or `payload`, tap **Start Capture**, optionally enter an action and
tap **Annotate**, and tap **Stop Capture** when finished. **Copy capture** puts
the current JSON snapshot on the clipboard; **Share capture** opens the Android
share sheet with a JSON file. Clearing displayed server logs does not delete the
capture or the server log file. Capture continues while the app is backgrounded
and its process remains alive, including when the server is stopped and
restarted. A new capture replaces the previous in-memory session, so export it
first. Capture is lost if the process is killed. Up to four immutable share
files are kept in the app's cache; older exports are deleted when sharing again
or Android may clear them.

For desktop testing, `python -m asyncio` provides an interactive asyncio
console. After starting a runtime, capture can be controlled independently:

```python
from core.runtime import start_runtime
from core import diagnostics

runtime = await start_runtime("config.xml", "bin")  # requires MongoDB
session_id = diagnostics.start("metadata")  # "fields" and "payload" are also supported
diagnostics.annotate("opened the lobby")
diagnostics.stop()
open("capture.json", "w", encoding="utf-8").write(diagnostics.export())
await runtime.close()
```

`start` accepts `max_events` (1–10,000, default 2,000) and `max_bytes`
(4,096–4,000,000, default 1,000,000) to bound retained event data. The queue
holds at most 1,024 events and drops new events rather than waiting if full
or capture control is busy;
oldest retained events are evicted at the limits. JSON envelope overhead is additional. Android uses the defaults, and keeps at
most four cached share files.
Export is a snapshot and can also be requested while capture is running.

The JSON contains `format_version`, unique `session_id`, UTC `started_at` and
`stopped_at`, `verbosity`, `dropped_events`, `evicted_events`, and `events`.
Packet events contain UTC `timestamp`, `server`, per-connection
`connection_id`, `direction`, hexadecimal `opcode`, direction-aware
`opcode_name` (or null), `payload_size` in bytes excluding the opcode, and
`outcome`. Outgoing size describes the transmitted frame after the opcode;
incoming size describes the decoded message after the opcode. Framing errors
instead report the buffered size and may not have an opcode. Optional
`subcommand` and `error_type` fields identify branches and exception classes;
exception messages are not exported. Events are recorded when processing
finishes, so their order may differ from timestamp order. Outcomes include
`processed`, `sent`, `ignored`, `rejected`, `partial`,
`unknown_opcode`, `unsupported_subcommand`, `malformed`, `handler_exception`,
and `send_exception`. Handler results reflect the instrumented branches, not a
guarantee that every aspect of a command is implemented. See
[`FUNCTIONALITY_MATRIX.md`](FUNCTIONALITY_MATRIX.md) for verified coverage.
An operation still in progress when capture stops is not transferred to a
later session and may not appear in the stopped capture.

`fields` adds a conservative `decoded_fields` object for recognized gameplay
messages: movement (unit ID and coordinates), unit edits (unit ID and item
counts), map changes (map ID and coordinates), profile operations, shop action
and numeric IDs, game/lab entry actions, chat channel, and ping values. These
are fixed-width protocol fields only; free-form strings, chat text, credentials,
and unknown command bytes are never included. The existing `subcommand` field
also identifies the branch of supported opcodes, including unsupported
subcommands. `payload` includes the same decoded fields and only includes raw
bytes for the fixed four-byte game ping/pong payload; all other payloads remain
redacted.

Annotation submission returns success only after its event is queued. Failed
submissions (including stopped/full capture) preserve the text in the Android
input. Successful events include the owning `session_id`.

Outgoing diagnostics identify opcodes only for standard `0xAA`-framed packets.
Nonstandard/headerless packet producers are reported with a null opcode and
their full byte count; instrumentation does not insert or change framing.

Even in `payload` mode, payloads are redacted except fixed-format game
ping/pong data; login, registration, unknown commands, and all other payloads
are never included. Ping/pong bytes are limited to 128 bytes. Annotation text is
included verbatim (maximum 512 characters): **do not enter passwords, account
details, or other sensitive information**. Review captures before copying or
sharing them. The clipboard and the selected share recipient are outside the
app's control.

Redistribution questions are tracked separately in
[`LICENSING_FOLLOW_UP.md`](LICENSING_FOLLOW_UP.md); retain the existing
[`NOTICE.md`](NOTICE.md) and [`LICENSE`](LICENSE).

## Versioning and releases

There is no separately published Python package version. Use Semantic Versioning
for tagged releases, named `vMAJOR.MINOR.PATCH` (for example, `v1.2.0`), and
record user-visible changes in the GitHub release notes.
