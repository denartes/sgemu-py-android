# Server functionality matrix

This is a source audit of the current Python server, not a claim of parity with
the original Shattered Galaxy service or an end-to-end game-client certification.
It covers the desktop and embedded Android backend. No server behavior was
changed for this audit.

## Status and scope

- **Implemented (I):** the stated, narrow behavior has an operational code path.
- **Partial (P):** some behavior exists, but important branches, validation, or
  data are missing or replaced with fixed replies.
- **Unimplemented (U):** no corresponding handler/system exists in this tree.
- **Outbound only (O):** a server response, not a missing inbound handler.

Statuses describe source behavior, not test coverage. References below are
repository-relative source links; line numbers identify this audited snapshot.
The opcode list is only the locally defined protocol subset, not a complete
specification of the original game's packets.

## Inbound packet handlers

There are **9 login** and **12 game** registered handlers. Every locally defined
client/shared opcode is registered; there are no locally defined inbound
opcodes with entirely missing handlers. Partial handlers and unsupported
subcommands still leave substantial functionality unimplemented.

### Login server

Registration: [login_server/handlers.py:32–42](login_server/handlers.py#L32-L42).
Opcode values: [sg/opcodes.py:4–18](sg/opcodes.py#L4-L18).

| Opcode (hex) | Constant / handler | Status | Actual behavior and limits |
| --- | --- | --- | --- |
| `0x00` | `CSM_WELCOME` / `on_welcome` | I | Sends the fixed handshake values `46381` and `168`. [Source](login_server/handlers.py#L45-L52). |
| `0x0B` | `CM_WELCOME2` / `on_welcome2` | P | Branch 0 returns the login address/port; branch 1 returns a fixed welcome payload. Other branches have no response. [Source](login_server/handlers.py#L55-L111). |
| `0x02` | `CSM_REGISTER` / `on_register` | I | Checks username/email availability and stages a temporary account; actual creation requires register-done. Does not validate password strength or account field formats. [Source](login_server/handlers.py#L136-L143), [model](data/models.py#L221-L247). |
| `0x03` | `CM_LOGIN` / `on_login` | I | Checks credentials, reports the result, adds a successful login to the IP-keyed queue, and redirects to the game port. [Source](login_server/handlers.py#L190-L197). Authentication limitations are listed below. |
| `0x05` | `CM_LWELCOME` / `on_login_welcome` | I | Sends the fixed registration-method response. [Source](login_server/handlers.py#L175-L180). |
| `0x0F` | `CSM_FACTION_DATA` / `on_faction_data` | P | Returns the bundled `faction_blob.bin` (or `SGEMU_FACTION_BLOB` override), not live faction state. [Source](login_server/handlers.py#L22-L27), [reply](login_server/handlers.py#L183-L187). |
| `0x42` | `CM_PLANET_DATA` / `on_planet_data` | P | Sends a fixed planet named `Hell` with constant statistics; no dynamic planet directory. [Source](login_server/handlers.py#L114-L133). |
| `0x04` | `CM_REGISTER_DONE` / `on_register_done` | I | Creates an account and one character from staged registration, assigns supplied faction/avatar/attributes, and adds default stats/units. No action without a staged account; account/player writes are separate, not transactional. [Source](login_server/handlers.py#L154-L172). |
| `0x57` | `CS_FRIEND_SELECT` / `on_friend_select` | P | Reads/discards the selected name and returns zero; no friend lookup or relationship state. [Source](login_server/handlers.py#L146-L151). |

### Game server

Registration: [game_server/handlers.py:24–37](game_server/handlers.py#L24-L37).
Opcode values: [sg/opcodes.py:21–43](sg/opcodes.py#L21-L43).

| Opcode (hex) | Constant / handler | Status | Actual behavior and limits |
| --- | --- | --- | --- |
| `0x2A` | `CSM_CHAT` / `on_chat` | P | Discards the requested chat type and broadcasts normal chat to the current map. No private, faction, or other requested channels. [Handler](game_server/handlers.py#L40-L43), [broadcast](game_server/send_packets.py#L20-L28). |
| `0x58` | `CM_PING` / `on_ping` | I | Echoes two int16 values in `SM_PONG`. [Source](game_server/handlers.py#L46-L51). |
| `0x80` | `CSM_MOVE` / `on_move` | P | Only subtype `0x16`: sets the player's or an owned unit's coordinates and broadcasts subtype `0x1A`. Unknown unit IDs are rejected; other subtypes are ignored. No speed, bounds, collision, or path validation. [Source](game_server/handlers.py#L87-L117). |
| `0x23` | `CM_PROFILE` / `on_profile_request` | P | Returns self/current-map player profiles, using real stored fields mixed with fixed metadata. No offline/global lookup. [Handler](game_server/handlers.py#L193-L202), [serializer](game_server/send_packets.py#L348-L400). |
| `0x25` | `CM_LEAVE_PROFILE` / `on_profile_leave` | I | Allocates tactics/clout/education/mechanical aptitude if their requested sum does not exceed available points. No progression system awards those points. [Source](game_server/handlers.py#L237-L248). |
| `0x2D` | `CM_SHOP_REQUEST` / `on_shop_request` | P | Action 1 lists units/prices; 2 buys a unit; 3 sells an owned unit. Purchase deducts resources without checking affordability/capacity/influence; sale awards exactly 1 money. Other actions do nothing; no item commerce. [Source](game_server/handlers.py#L158-L190), [catalog](game_server/send_packets.py#L170-L204). |
| `0x0E` | `CSM_GAME_ENTER` / `on_game_enter` | P | Types 1/2 receive fixed acknowledgements. Other types do nothing; actual player loading/map join occurs in the connection lifecycle, not this handler. [Handler](game_server/handlers.py#L64-L80), [lifecycle](game_server/client.py#L48-L82). |
| `0x15` | `CM_DISCONNECT` / `on_disconnect_packet` | I | Invokes idempotent disconnect cleanup: map leave, socket close, ID return, and attempted character save. [Handler](game_server/handlers.py#L251-L252), [cleanup](game_server/client.py#L140-L158). |
| `0x33` | `CSM_LAB_ENTER` / `on_lab_enter` | P | Echoes an int32 with fixed status fields; no research, repair, or upgrade processing. [Source](game_server/handlers.py#L54-L61). |
| `0x22` | `CM_UNIT_EDIT` / `on_unit_edit` | P | Moves items between player inventory and an owned unit's nine slots, optionally renames the unit, and sends updates. Checks slot range/occupancy, but not unit binding compatibility, weight, technology, or resource requirements. [Source](game_server/handlers.py#L120-L155). |
| `0x2E` | `CM_MAPCHANGE_REQUEST` / `on_map_change_request` | P | Accepts requested map ID/coordinates, leaves/joins maps, and sends load/name/entry packets. Creates unknown IDs as battle zones; no adjacency, terrain, ownership, or entry-rule validation. [Source](game_server/handlers.py#L205-L234). |
| `0x47` | `CSM_PLAYER_NAME` / `on_name_request` | I | Returns names of players currently in this map, not a global directory. [Handler](game_server/handlers.py#L83-L84), [reply](game_server/send_packets.py#L207-L217). |

### Outbound and unhandled packets

These **O** constants are responses, so absence from inbound dispatch is expected:

| Server | Outbound-only constants (hex) | Producers |
| --- | --- | --- |
| Login | `SM_WELCOME2` (`0x46`), `SM_SENDIP` (`0x03`), `CS_PLANET_DATA` (`0x40`), `SM_REG_METHOD` (`0x06`), `SM_FRIEND_SELECT` (`0x55`) | [Handlers](login_server/handlers.py#L55-L187), [redirect](login_server/send_packets.py#L30-L42). |
| Game | `SM_PLAYER_STATS` (`0x15`), `SM_UNIT_STAT` (`0x16`), `SM_MAP_LOAD` (`0x17`), `SM_PLAYER_LEAVE` (`0x19`), `SM_INVENTORY_UPDATE` (`0x1F`), `SM_PLAYER_APPEAR` (`0x20`), `SM_PROFILE` (`0x27`), `SM_SHOP_RESPONSE` (`0x2F`), `SM_PLAYER_NAME_BATTLE` (`0x48`), `SM_PONG` (`0x56`) | [Send packets](game_server/send_packets.py#L53-L400), [pong](game_server/handlers.py#L46-L51). |

Shared `CSM_*` packets are also used for replies. Values are direction/server
dependent: login `0x03` is both login request and address response; game `0x15`
is both disconnect request and player-stat response.

Additional literal outgoing packets exist: login welcome `0x7E`; game entry
`0x0E`, battle unit appearance `0x18`, and fixed battle packets `0x43`/`0x3E`.
The battle unit-ID list is written without `write_header`, so its framing is not
established as correct by this audit.
[Login welcome](login_server/send_packets.py#L45-L50),
[game welcome](game_server/client.py#L88-L105),
[battle output](game_server/send_packets.py#L98-L158).

Any inbound opcode absent from the registries is **U**: the receive loops log
and ignore it rather than dispatching a fallback handler. No attack, skill,
objective, or battle-result handler is registered. This does not assign guessed
opcode numbers to missing original-game features.
[Login dispatch](login_server/client.py#L55-L74),
[game dispatch](game_server/client.py#L107-L116).

## Gameplay systems

| System | Status | Existing capability / missing behavior | Evidence |
| --- | --- | --- | --- |
| Character creation and initial roster | I | One character per account; starts with 300000 money and Shade, Pegasus-Mk9, RCShade units. Four level-1 divisions; default equipment selected from bindings (technology level 2, excluding names containing `Gold`). | [Creation](login_server/handlers.py#L154-L172), [defaults](data/models.py#L179-L218), [roster](data/models.py#L422-L429), [unique account link](data/database.py#L204-L212). |
| Map presence and local multiplayer | P | Base maps `100706`/`100106`, in-memory membership, appear/leave/name broadcasts, local chat and direct coordinate movement. No persistent world, validated travel, or authoritative movement. | [Startup](game_server/server.py#L41-L50), [membership](game_server/game_map.py#L16-L59), handlers above. |
| Unit roster and inventory | P | Create/remove units, equip/unequip items, custom names, inventory/stat packets. Unit data remains embedded in the player. `max_units()`/influence/max-weight formulas exist but are not enforced on purchase/equipment. | [Actions](game_server/player_actions.py#L16-L42), [formulas](data/models.py#L50-L57), [weight](data/models.py#L99-L104), [capacity](data/models.py#L172-L176), handlers above. |
| Economy | P | Stored money/ore/silicon/uranium/sulfur, static unit catalog, resource deductions and token sale credit. No resource production, item shop, or affordability enforcement. | [Shop](game_server/handlers.py#L158-L190), [stored fields](data/models.py#L333-L337). |
| Profiles, ranks, progression | P | Displays divisions, XP, rank labels, honor, prestige, records; permits spending existing attribute points. XP thresholds/influence/weight formulas exist. `total_honor()` always returns 200; no XP award, leveling, reincarnation, honor, or win/loss update loop. | [Models](data/models.py#L44-L57), [unit formulas](data/models.py#L99-L104), [honor](data/models.py#L175-L176), [profile](game_server/send_packets.py#L348-L400). |
| Factions, planets, friends | P | Character stores faction; login sends fixed faction/planet data and friend acknowledgement. No faction warfare, planet ownership simulation, or friend relationships. | Login handlers above; [character fields](data/models.py#L143-L170). |
| Laboratory | P | Entry acknowledgement and equipment/rename editing only. Research, repairs, upgrades, and their economy are U. | Game lab/edit handlers above. |
| Trading, guilds/regiments, quests, matchmaking | U | No corresponding gameplay state machine or registered packet handlers in the audited tree. | [Complete game registry](game_server/handlers.py#L24-L37), [player model](data/models.py#L143-L176), [map model](game_server/game_map.py#L22-L59). |

## Character and unit persistence

| Area | Status | What survives / limitations | Evidence |
| --- | --- | --- | --- |
| Storage backends | I | Desktop `main.py` uses MongoDB (`SGEmu`, `Users`/`Players`). Shared runtime can select SQLite; Android does so. SQLite stores JSON documents in `documents`, with auxiliary uniqueness tables, not separate relational character/unit tables. | [Desktop](main.py#L24-L26), [selection](core/runtime.py#L39-L55), [schema](data/database.py#L27-L48), [collections](data/database.py#L184-L212), [Android](android_server.py#L29-L35). |
| Account data | I | ID, lowercased username/email, password digest; unique username/email and player `userid`. Passwords use unsalted MD5 (not suitable for public deployment). | [Account writes/login](data/models.py#L221-L260), [indexes](data/database.py#L204-L212). |
| Character document | I | ID/account link, name, faction, avatar, attributes/points, four divisions (type/level/rank/XP), records, prestige/honor, resources, reincarnation, map ID and x/y, units and inventory serialize/load. Stored progression fields do not imply working progression. | [Serialization](data/models.py#L304-L395). |
| Units and equipment | I | Embedded units retain DB ID, type/custom name, level/HP/XP/kills, and nine equipment slots (item DB ID/type ID); loose inventory retains item IDs. No independent unit save: saved with character. | [Unit serialization](data/models.py#L263-L301), [embedding](data/models.py#L315-L343). |
| Save/load lifecycle | P | Character inserted at registration, loaded by account at game connect, full-document upsert queued every 60 seconds and attempted on disconnect. Mutations are not immediately durable; crashes can lose unsaved changes, and failed saves are logged without a durable retry queue. Account and character creation are separate writes. | [CRUD](data/models.py#L398-L419), [periodic save](game_server/server.py#L52-L69), [disconnect](game_server/client.py#L140-L158), [runner](core/runner.py#L25-L38). |
| Runtime identity/location | P | Unit/player session IDs are regenerated. Player x/y serialize, but login always overrides saved map ID with `100106`. Unit x/y belong only to runtime `Unit`, not `UnitDB`, and battle load resets them to the player's position. | [Models](data/models.py#L78-L104), [login](game_server/client.py#L54-L78), [battle positioning](game_server/send_packets.py#L98-L103). |
| Queue/world/battle persistence | U | Login queue, maps, membership, and unit runtime positions are memory-only; no world/battle snapshot or recovery system. SQLite's adapter supports only the small Mongo-style operation subset used here, not a general MongoDB replacement. | [Queue](data/login_queue.py#L10-L34), [maps](game_server/game_map.py#L22-L59), [adapter](data/database.py#L61-L181). |

## Battle simulation

| Capability | Status | Audit finding | Evidence |
| --- | --- | --- | --- |
| Battle-zone entry and unit appearance | P | Unknown requested maps become battle zones. Sends battle names/map flags and own-unit appearance data with many fixed fields; positions units at player coordinates. This is packet scaffolding, not a simulated battle. | [Entry](game_server/handlers.py#L205-L234), [packets](game_server/send_packets.py#L71-L158), [battle names](game_server/send_packets.py#L220-L231). |
| Unit movement | P | Owned units can have x/y changed and broadcast. No travel interpolation, collision, terrain, pathfinding, or movement-speed enforcement. | [Movement](game_server/handlers.py#L87-L117). |
| Combat statistics | P | Static XML loads health/armor/speed/view range and item damage/range/cooldown/energy fields. Unit packets combine stored HP/XP/kills and some static stats with constants; no runtime combat consumer calculates attacks. | [Static types](data/data_loader.py#L42-L67), [item types](data/data_loader.py#L100-L130), [unit output](data/models.py#L106-L140). |
| Attack, targeting, damage, death, abilities, AI | U | No combat handlers, damage resolution, cooldown/energy processing, death/respawn logic, or AI update loop. HP/kills fields are storage/output, not evidence of combat. | [Handler registry](game_server/handlers.py#L24-L37), [map class](game_server/game_map.py#L22-L59), [unit model](data/models.py#L78-L140). |
| Objectives, teams, timers, results, rewards | U | No objective capture, team/faction battle rules, battle lifecycle/win conditions, results, or reward distribution. Map packet timestamps/flags are constants. | [Map output](game_server/send_packets.py#L71-L95), [server work](game_server/server.py#L38-L69), [map state](game_server/game_map.py#L22-L59). |
| Simulation tick | U | `ticks()` supplies a wall-clock-derived movement timestamp (100 units/second), not a simulation loop. The recurring server task saves players; the generic scheduler schedules delayed callbacks, not battles. | [Ticks/save loop](game_server/server.py#L38-L69), [movement timestamp](game_server/handlers.py#L104-L108), [scheduler](core/scheduler.py#L12-L34). |

## Operational limitations and verification

- Both listeners share one process and one login queue; RPC configuration is
  compatibility data, not an RPC service. Handoff is keyed only by source IP,
  expires after 10 seconds by default, and is consumed once. Concurrent logins
  from the same IP overwrite each other; there is no session-token handoff.
  [Runtime](core/runtime.py#L56-L65), [queue](data/login_queue.py#L10-L34).
- Desktop redirect uses `cfg.ls.wanip` with the game port, not `cfg.gs.wanip`;
  separate advertised login/game hosts are not supported by that code path.
  [Redirect](login_server/send_packets.py#L30-L42).
- Legacy packet encryption is not TLS. Raw receive payloads and login
  send/unknown-packet dumps are logged; these diagnostics can contain sensitive
  protocol data. Public deployment needs authentication, transport, logging,
  and input-validation hardening.
  [Framing/logging](sg/sg_packet.py#L85-L143),
  [login diagnostics](login_server/client.py#L55-L95).
- Numerous welcome, map, player, unit, profile, and battle fields are fixed or
  unknown. Latin-1 strings use a one-byte length and replacement encoding;
  general Unicode/long-string support is not established.
  [String encoding](sg/sg_packet.py#L48-L55), packet producers above.
- `core/client.py` is a placeholder, not a functional shared client base.
  Networking/dispatch is implemented in the separate login/game clients; this
  placeholder does not mean those TCP servers are unimplemented.
  [Placeholder](core/client.py#L1-L3),
  [login client](login_server/client.py#L22-L110),
  [game client](game_server/client.py#L26-L158).
- Android is a private evaluation runtime with loopback-only listeners and
  app-private SQLite/logs. OS/process termination can interrupt saves; it does
  not add gameplay or combat capabilities.
  [Bridge](android_server.py#L29-L35), [logs](android_server.py#L61-L74),
  [runtime](core/runtime.py#L57-L60),
  [Android setup](README.md#android-private-evaluation-build).

Existing automated checks provide limited, specific evidence:

| Test file | Covered behavior | Not established |
| --- | --- | --- |
| [tests/test_login_flow.py](tests/test_login_flow.py) | TCP connection welcome and welcome-opcode reply. | Full registration/login/game handoff against a real client. |
| [tests/test_game_flow.py](tests/test_game_flow.py) | Handler-level ping/pong and lab int32 echo. | Movement, shop, equipment, profiles, map transitions, or combat. |
| [tests/test_sqlite_database.py](tests/test_sqlite_database.py) | Account uniqueness/login, player name save/load, counter, account persistence after reopen. | Unit/equipment field round trips, crash recovery, MongoDB integration. |
| [tests/test_server_runtime.py](tests/test_server_runtime.py), [tests/test_android_server.py](tests/test_android_server.py) | Loopback binding, startup/stop/restart and Python Android bridge. | APK/device behavior or end-to-end gameplay. |
| [tests/test_packet.py](tests/test_packet.py), [tests/test_sg_packet.py](tests/test_sg_packet.py), [tests/test_cipher.py](tests/test_cipher.py), [tests/test_data_loader.py](tests/test_data_loader.py), [tests/test_login_queue.py](tests/test_login_queue.py) | Packet primitives/framing/cipher, XML loading, queue consumption/expiry. | Original-client compatibility for all serialized packets or a complete protocol specification. |

Run the existing checks from the repository root:
`ruff check .`, `ruff format --check .`, and `python -m pytest`.
No MongoDB service is required by the current test suite. Update this matrix
alongside future handler/system changes; do not infer implemented gameplay
solely from new model fields, XML data, or opcode constants.
