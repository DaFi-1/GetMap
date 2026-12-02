import base64
import os
import sqlite3
import main


def test_init_db_and_default_tags(tmp_path):
    db = str(tmp_path / "test.db")
    main.init_db(db)
    # Calling twice exercises ALTER TABLE OperationalError branch
    main.init_db(db)
    tags = main.get_tags(db)
    assert "padaria" in tags
    assert "ongs_pb" in tags


def test_get_tags_error(tmp_path):
    assert main.get_tags(str(tmp_path / "missing_dir" / "bad.db")) == []


def test_add_tag_validation_and_error(tmp_path):
    db = str(tmp_path / "test.db")
    main.init_db(db)
    assert main.add_tag("   ", db)["success"] is False
    res = main.add_tag("clinica", db)
    assert res["success"] is True
    assert "clinica" in main.get_tags(db)
    bad = main.add_tag("x", str(tmp_path / "no_dir" / "bad.db"))
    assert bad["success"] is False


def test_commit_tag_items_dedup_and_error(tmp_path):
    db = str(tmp_path / "test.db")
    main.init_db(db)
    items = [
        {
            "phone": "83999990001",
            "title": "Local 1",
            "category": "ONG",
            "address": "Rua A",
            "rating": "4.8",
            "latitude": "-7.1",
            "longitude": "-35.5",
            "place_id": "0x1:0x1",
            "url": "https://maps.google.com/1",
        },
        {
            "phone": "",
            "title": "Local Sem Tel",
            "category": "ONG",
            "address": "Rua B",
            "place_id": "",
            "url": "https://maps.google.com/2",
        },
    ]
    res1 = main.commit_tag_items(items, "ONGS", db)
    assert res1["success"] is True
    assert res1["saved"] == 2
    assert res1["skipped"] == 0

    # Duplicate phone and duplicate place_id should be skipped
    res2 = main.commit_tag_items(
        [
            {"phone": "83999990001", "place_id": "0x9:0x9", "url": "https://maps.google.com/3"},
            {"phone": "83999990002", "place_id": "0x1:0x1", "url": "https://maps.google.com/4"},
        ],
        "ONGS",
        db,
    )
    assert res2["success"] is True
    assert res2["saved"] == 0
    assert res2["skipped"] == 2

    err = main.commit_tag_items(items, "ONGS", str(tmp_path / "no_dir" / "bad.db"))
    assert err["success"] is False


def test_db_totals_and_existing_keys_and_errors(tmp_path):
    db = str(tmp_path / "test.db")
    main.init_db(db)
    main.commit_tag_items(
        [
            {"phone": "83988881111", "place_id": "0x10:0x1", "url": "u1", "title": "A"},
            {"phone": "", "place_id": "0x10:0x2", "url": "u2", "title": "B"},
        ],
        "padaria",
        db,
    )
    totals = main.get_db_totals(db)
    assert len(totals) == 1
    assert totals[0]["phones"] == 1
    assert totals[0]["disponiveis"] == 1
    assert totals[0]["usados"] == 0

    keys = main.get_existing_keys(db)
    assert keys["phones"] == ["83988881111"]
    assert set(keys["place_ids"]) == {"0x10:0x1", "0x10:0x2"}

    assert main.get_db_totals(str(tmp_path / "no_dir" / "bad.db")) == []
    assert main.get_existing_keys(str(tmp_path / "no_dir" / "bad.db")) == {"phones": [], "place_ids": []}


def test_settings_places_toggle_reset_and_errors(tmp_path):
    db = str(tmp_path / "test.db")
    main.init_db(db)
    assert main.save_setting("auto_pan", "0", db)["success"] is True
    assert main.get_settings(db)["auto_pan"] == "0"
    assert main.get_settings(str(tmp_path / "no_dir" / "bad.db")) == {}
    assert main.save_setting("k", "v", str(tmp_path / "no_dir" / "bad.db"))["success"] is False

    main.commit_tag_items(
        [{"phone": "83977771111", "title": "Padaria X", "url": "u1"}],
        "padaria",
        db,
    )
    places = main.get_tag_places("padaria", db)
    assert len(places) == 1
    assert places[0]["msg"] == "OFF"

    assert main.toggle_place_msg("83977771111", "ON", db)["success"] is True
    assert main.get_tag_places("padaria", db)[0]["msg"] == "ON"

    res_reset_tag = main.reset_tag_on("padaria", db)
    assert res_reset_tag["success"] is True
    assert main.get_tag_places("padaria", db)[0]["msg"] == "OFF"

    assert main.reset_db(db)["success"] is True
    assert main.get_tag_places("padaria", db) == []

    bad_db = str(tmp_path / "no_dir" / "bad.db")
    assert main.get_tag_places("padaria", bad_db) == []
    assert main.toggle_place_msg("1", "ON", bad_db)["success"] is False
    assert main.reset_tag_on("padaria", bad_db)["success"] is False
    assert main.reset_db(bad_db)["success"] is False


def test_export_and_import_db(tmp_path):
    db1 = str(tmp_path / "db1.db")
    db2 = str(tmp_path / "db2.db")
    dl_dir = str(tmp_path / "downloads")
    main.init_db(db1)
    main.init_db(db2)

    main.add_tag("custom_tag", db1)
    main.commit_tag_items(
        [
            {"phone": "83911112222", "title": "P1", "url": "u1"},
            {"phone": "83911113333", "title": "P2", "url": "u2"},
        ],
        "custom_tag",
        db1,
    )
    # Pre-insert one duplicate in db2
    main.commit_tag_items([{"phone": "83911112222", "title": "P1", "url": "u1"}], "custom_tag", db2)

    exp = main.export_db(db1, downloads_dir=dl_dir)
    assert exp["success"] is True
    assert os.path.exists(os.path.join(dl_dir, "getmap_backup.db"))

    imp = main.import_db("data:application/octet-stream;base64," + exp["b64"], db_path=db2, tmp_path=str(tmp_path / "tmp_imp.db"))
    assert imp["success"] is True
    assert "1 novos registros, 1 ja existentes ignorados" in imp["msg"]

    # Export error
    assert main.export_db(str(tmp_path / "missing.db"), downloads_dir=dl_dir)["success"] is False

    # Import invalid: missing places table
    empty_db = str(tmp_path / "empty.db")
    sqlite3.connect(empty_db).close()
    with open(empty_db, "rb") as f:
        b64_empty = base64.b64encode(f.read()).decode("ascii")
    assert main.import_db(b64_empty, db_path=db2, tmp_path=str(tmp_path / "tmp2.db"))["success"] is False

    # Import invalid: places table without phone column
    no_phone_db = str(tmp_path / "nophone.db")
    c = sqlite3.connect(no_phone_db)
    c.execute("CREATE TABLE places (title TEXT)")
    c.close()
    with open(no_phone_db, "rb") as f:
        b64_nophone = base64.b64encode(f.read()).decode("ascii")
    assert main.import_db(b64_nophone, db_path=db2, tmp_path=str(tmp_path / "tmp3.db"))["success"] is False

    # Import corrupted base64
    assert main.import_db("!!!not_base64!!!", db_path=db2, tmp_path=str(tmp_path / "tmp4.db"))["success"] is False
