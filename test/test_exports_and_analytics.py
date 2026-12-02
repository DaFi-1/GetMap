import json
import main


def test_export_tag_html_plain_and_whatsapp(tmp_path):
    db = str(tmp_path / "test.db")
    dl = str(tmp_path / "dl")
    out = str(tmp_path / "numbers.html")
    main.init_db(db)

    # Empty tag fails
    empty_res = main.export_tag_html("ONGS", 5, db_path=db, downloads_dir=dl, local_output_path=out)
    assert empty_res["success"] is False

    main.commit_tag_items(
        [
            {"phone": "83991110001", "title": "ONG 1", "url": "u1"},
            {"phone": "83991110002", "title": "ONG 2", "url": "u2"},
        ],
        "ONGS",
        db,
    )

    # Plain format (default from settings)
    res_plain = main.export_tag_html("ONGS", 1, only_off=True, db_path=db, downloads_dir=dl, local_output_path=out)
    assert res_plain["success"] is True
    assert res_plain["count"] == 1
    assert "<li>83991110001</li>" in res_plain["html"]

    # WhatsApp format for remaining OFF
    res_wa = main.export_tag_html("ONGS", 5, only_off=True, fmt="whatsapp", db_path=db, downloads_dir=dl, local_output_path=out)
    assert res_wa["success"] is True
    assert "https://wa.me/5583991110002" in res_wa["html"]

    # Error path
    assert main.export_tag_html("ONGS", 1, db_path=str(tmp_path / "bad_dir" / "x.db"))["success"] is False


def test_export_tag_csv(tmp_path):
    db = str(tmp_path / "test.db")
    dl = str(tmp_path / "dl")
    main.init_db(db)

    assert main.export_tag_csv("ONGS", db_path=db, downloads_dir=dl)["success"] is False

    main.commit_tag_items(
        [{"phone": "83981112222", "title": "ONG CSV", "category": "ONG", "address": "Rua X", "url": "u1"}],
        "ONGS",
        db,
    )
    res = main.export_tag_csv("ONGS", db_path=db, downloads_dir=dl)
    assert res["success"] is True
    assert "ONG CSV" in res["csv"]
    assert main.export_tag_csv("ONGS", db_path=str(tmp_path / "bad_dir" / "x.db"))["success"] is False


def test_graphs_and_mapgraph_data(tmp_path):
    db = str(tmp_path / "test.db")
    states_file = str(tmp_path / "states.json")
    with open(states_file, "w", encoding="utf-8") as f:
        json.dump([{"uf": "PB", "name": "Paraiba", "polys": []}], f)

    main.init_db(db)
    main.commit_tag_items(
        [
            {"phone": "83999990001", "title": "A", "category": "ONG", "latitude": "-7.11", "longitude": "-35.55", "url": "u1"},
            {"phone": "84999990002", "title": "B", "category": "ONG", "latitude": "-5.79", "longitude": "-35.20", "url": "u2"},
            {"phone": "", "title": "C", "category": "", "latitude": "invalid", "longitude": "invalid", "url": "u3"},
        ],
        "ONGS",
        db,
    )
    main.toggle_place_msg("84999990002", "ON", db)

    g = main.get_graphs_data(db)
    assert g["summary"]["total_places"] == 3
    assert g["summary"]["total_phones"] == 2
    assert g["summary"]["total_off"] == 1
    assert g["summary"]["total_on"] == 1

    assert main.get_graphs_data(str(tmp_path / "bad_dir" / "x.db"))["summary"]["total_places"] == 0

    mg_all = main.get_mapgraph_data("ALL", "ONGS", db_path=db, states_path=states_file)
    assert len(mg_all["states"]) == 1
    assert len(mg_all["points"]) == 2
    assert mg_all["by_uf"]["PB"]["off"] == 1
    assert mg_all["by_uf"]["RN"]["on"] == 1

    mg_off = main.get_mapgraph_data("OFF", "ALL", db_path=db, states_path=states_file)
    assert len(mg_off["points"]) == 1

    mg_on = main.get_mapgraph_data("ON", "ALL", db_path=db, states_path=states_file)
    assert len(mg_on["points"]) == 1

    mg_err = main.get_mapgraph_data("ALL", "ALL", db_path=str(tmp_path / "bad_dir" / "x.db"), states_path=states_file)
    assert mg_err["points"] == []
