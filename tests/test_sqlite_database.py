"""SQLite persistence used by the embedded Android runtime."""

from data import database as db
from data import models


def test_sqlite_user_and_player_persistence(tmp_path):
    database_path = tmp_path / "server.sqlite3"
    try:
        db.initialize_sqlite_database(database_path)
        db.create_database()

        user = models.User(db.new_id(), "Pilot", "pilot@example.test", "password")
        assert models.register_user(user)
        assert models.login("PILOT", "password") == (
            0,
            models.LOGIN_OK,
            user.id,
        )
        assert not models.register_user(
            models.User(db.new_id(), "pilot", "other@example.test", "password")
        )
        assert models.check_user("other", "PILOT@example.test", "password")[0] == -2

        player = models.new_player()
        player.id = db.new_id()
        player.user_id = user.id
        player.name = user.user
        models.register_player(player)
        loaded = models.get_player_by_user_id(user.id)
        loaded.name = "Saved Pilot"
        models.save_player(loaded)
        assert models.get_player_by_user_id(user.id).name == "Saved Pilot"

        assert db.new_iid(db.users_collection) == 1
        assert db.new_iid(db.users_collection) == 2
    finally:
        db.close_database()

    db.initialize_sqlite_database(database_path)
    try:
        db.create_database()
        assert models.login("pilot", "password")[0] == 0
    finally:
        db.close_database()
