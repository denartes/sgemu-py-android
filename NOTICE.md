# Attribution and licensing notice

## Project history

- **ThreeSix** created SGEmu, a Shattered Galaxy server emulator. The
  [original Google Code project](https://code.google.com/archive/p/sgemu/)
  documented its license as BSD-3-Clause.
- **sinni800** published the [Go SGEmu project](https://github.com/sinni800/sgemu),
  an export of the original project and the upstream for the Python port.
- **yinjiuxun** published the [SGEmu Python port](https://github.com/yinjiuxun/sgemu-py),
  from which this repository was forked.

The original SGEmu code is subject to its BSD-3-Clause license and any
applicable upstream copyright notices. The licensing of contributions in the
Go export and Python port beyond the original code has not been confirmed;
their inclusion here does not establish a license grant for those contributions.

Original contributions made to this fork by its maintainers are licensed under
BSD-3-Clause; see [LICENSE](LICENSE). That grant does not change the license
or ownership of upstream or third-party material.

## Third-party material

- The game-data XML files in [`bin/`](bin/) and
  [`login_server/faction_blob.bin`](login_server/faction_blob.bin) may contain
  game-related material. Their provenance and redistribution rights have not
  been confirmed.
- Shattered Galaxy, its client, artwork, names, and other game assets belong
  to their respective rights holders. The BSD license does not grant rights
  to proprietary game assets; obtain any necessary permissions separately.
- [PyMongo](https://github.com/mongodb/mongo-python-driver), listed in
  `requirements.txt`, is a separate dependency licensed under the
  [Apache License 2.0](https://github.com/mongodb/mongo-python-driver/blob/master/LICENSE).
- MongoDB and the optional test dependency pytest are separately distributed
  software, subject to their own licenses. Consult the license accompanying
  the version used.

Retain applicable third-party notices and verify permissions before use or
redistribution of material whose licensing is unconfirmed.
