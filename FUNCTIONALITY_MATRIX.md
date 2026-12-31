# Protocol functionality matrix

This matrix describes behavior verified in the current Python handlers and
tests, not complete client compatibility. No earlier matrix was present in
this checkout. Opcodes are client-to-server unless otherwise noted.

| Server | Opcode | Current behavior | Coverage / limitation |
| --- | --- | --- | --- |
| Login | `0x00` CSM_WELCOME | Responds with welcome values | TCP response covered by `test_login_flow.py` |
| Login | `0x0B` CM_WELCOME2 | Branches 0 and 1 return different responses | Other branches ignored and reported as unsupported |
| Login | `0x02`, `0x03`, `0x04` | Registration, login, and registration completion | Failures rejected; completion without pending registration ignored; payloads redacted |
| Login | `0x42` CM_PLANET_DATA | Returns fixed planet data | Partial, not dynamic world state |
| Login | `0x0F` CSM_FACTION_DATA | Sends bundled faction blob | Depends on packaged binary asset |
| Game | `0x58` CM_PING | Returns `0x56` SM_PONG | Handler and diagnostic tests cover ping/pong |
| Game | `0x0E` CSM_GAME_ENTER | Handles types 1 and 2 | Type 2 uses fixed values; other types unsupported |
| Game | `0x80` CSM_MOVE | Handles movement type `0x16` | Other types unsupported; unknown unit ignored |
| Game | `0x2D` CM_SHOP_REQUEST | Handles information, unit buy, and unit sell | Buy/sell partial; other actions unsupported |
| Game | `0x33` CSM_LAB_ENTER | Returns fixed/echoed fields | Partial |
| Game | `0x22` CM_UNIT_EDIT | Changes equipment and custom name for a known unit | Partial; unknown unit ignored |
| Game | `0x23`, `0x25` | Reads profile and applies available points | Missing profile ignored; excessive points rejected |
| Both | Unregistered opcodes | No handler is invoked | Reported as `unknown_opcode` in capture |

Packet handling and branch outcomes are based on `login_server/handlers.py`,
`game_server/handlers.py`, and `sg/sg_packet.py`. The matrix does not assert
that unlisted commands are complete or supported.
