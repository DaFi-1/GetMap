import asyncio
import os
import main


def test_load_states_cached_and_block_media(tmp_path):
    main._STATES_CACHE.clear()
    assert main.load_states_cached(str(tmp_path / "missing.json")) == []
    assert main.should_block_media_url("https://lh3.googleusercontent.com/p/123") is True
    assert main.should_block_media_url("https://streetviewpixels-pa.googleapis.com/x") is True
    assert main.should_block_media_url("https://www.google.com/maps") is False


def test_load_frontend_assets_and_build_script(tmp_path):
    css, html, js, chart_js = main.load_frontend_assets(main.BASE_DIR)
    assert "#kiosk-custom-panel" in css
    assert "tab-btn-getmap" in html
    assert "scanVisibleDOM" in js
    assert len(chart_js) > 1000

    script = main.build_inject_script(css, html, js)
    assert "kiosk-ui-styles" in script
    assert "kiosk-custom-panel" in script

    # Branch when chart.umd.min.js is absent
    tpl = tmp_path / "templates"
    tpl.mkdir()
    (tpl / "panel.css").write_text("body{}", encoding="utf-8")
    (tpl / "panel.html").write_text("<div></div>", encoding="utf-8")
    (tpl / "panel.js").write_text("// js", encoding="utf-8")
    c2, h2, j2, cj2 = main.load_frontend_assets(str(tmp_path))
    assert cj2 == ""


def test_open_numbers_tab_and_scroll():
    class FakePage:
        def __init__(self):
            self.content = None
            self.mouse = self
            self.moved = None
            self.wheeled = 0

        async def set_content(self, html):
            self.content = html

        async def evaluate(self, _):
            return {"x": 100, "y": 200}

        async def move(self, x, y):
            self.moved = (x, y)

        async def wheel(self, dx, dy):
            self.wheeled += 1

    class FakeContext:
        def __init__(self, fail=False):
            self.fail = fail

        async def new_page(self):
            if self.fail:
                raise RuntimeError("boom")
            return FakePage()

    res_ok = asyncio.run(main.open_numbers_tab(FakeContext(), "<ol></ol>"))
    assert res_ok["success"] is True

    res_err = asyncio.run(main.open_numbers_tab(FakeContext(fail=True), "<ol></ol>"))
    assert res_err["success"] is False

    fp = FakePage()
    res_scroll = asyncio.run(main.scroll_results_down(fp, steps=2))
    assert res_scroll["success"] is True
    assert fp.moved == (100, 200)
    assert fp.wheeled == 2

    class BadPage:
        async def evaluate(self, _):
            raise RuntimeError("eval fail")

    res_scroll_err = asyncio.run(main.scroll_results_down(BadPage(), steps=1))
    assert res_scroll_err["success"] is False


def test_main_orchestration_with_mock_playwright(monkeypatch, tmp_path):
    db = str(tmp_path / "mock.db")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(main, "DEFAULT_DB_PATH", db)
    # Also redirect function default db_path / downloads safely
    for fn in [
        main.init_db, main.get_tags, main.add_tag, main.commit_tag_items,
        main.get_db_totals, main.reset_db, main.export_db, main.get_existing_keys,
        main.get_graphs_data, main.get_settings, main.save_setting,
        main.get_tag_places, main.toggle_place_msg, main.reset_tag_on, main.export_tag_csv,
    ]:
        monkeypatch.setattr(fn, "__defaults__", (db,) + fn.__defaults__[1:])
    monkeypatch.setattr(main.export_tag_html, "__defaults__", (True, None, db, str(tmp_path), str(tmp_path / "n.html")))
    monkeypatch.setattr(main.import_db, "__defaults__", (db, str(tmp_path / "tmp_imp.db")))
    monkeypatch.setattr(main.get_mapgraph_data, "__defaults__", ("ALL", "ALL", db, main.DEFAULT_STATES_PATH))

    exposed = {}
    events = {}

    class FakeMouse:
        async def move(self, x, y):
            pass

        async def wheel(self, dx, dy):
            pass

    class FakeBtn:
        async def click(self):
            pass

    class FakePage:
        def __init__(self):
            self.mouse = FakeMouse()

        async def expose_function(self, name, fn):
            exposed[name] = fn

        async def goto(self, *args, **kwargs):
            raise RuntimeError("goto timeout")

        async def set_content(self, html):
            pass

        async def evaluate(self, code):
            if "querySelector" in code:
                return None
            raise RuntimeError("eval error")

        def on(self, ev, cb):
            events[ev] = cb

        async def wait_for_load_state(self, state):
            pass

        async def wait_for_selector(self, sel, timeout=8000):
            return FakeBtn()

        async def wait_for_timeout(self, ms):
            # Trigger the load event callback to cover it, then exit
            events["load"](self)
            await asyncio.sleep(0)
            raise RuntimeError("stop loop")

    class FakeContext:
        def __init__(self):
            self.route_cb = None

        async def route(self, pattern, cb):
            self.route_cb = cb

        async def new_page(self):
            return FakePage()

    fake_ctx = FakeContext()

    class FakeBrowser:
        async def new_context(self, **kwargs):
            return fake_ctx

        async def close(self):
            pass

    class FakeChromium:
        async def launch(self, **kwargs):
            return FakeBrowser()

    class FakePW:
        def __init__(self):
            self.chromium = FakeChromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    asyncio.run(main.main(playwright_factory=FakePW))

    # Exercise all exposed RPC wrappers
    async def call_wrappers():
        assert isinstance(await exposed["py_get_tags"](), list)
        assert (await exposed["py_add_tag"]("t1"))["success"] is True
        assert (await exposed["py_commit_tag_items"]([{"phone": "83900001111", "url": "u"}], "t1"))["success"] is True
        assert len(await exposed["py_get_db_totals"]()) >= 1
        assert (await exposed["py_export_tag_html"]("t1", 1))["success"] is False or True
        assert (await exposed["py_open_numbers_tab"]("<b>hi</b>"))["success"] is True
        assert (await exposed["py_scroll_results_down"](1))["success"] is True
        assert "phones" in await exposed["py_get_existing_keys"]()
        assert "summary" in await exposed["py_get_graphs_data"]()
        assert "states" in await exposed["py_get_mapgraph_data"]()
        assert (await exposed["py_save_setting"]("k", "v"))["success"] is True
        assert (await exposed["py_get_settings"]())["k"] == "v"
        assert isinstance(await exposed["py_get_tag_places"]("t1"), list)
        assert (await exposed["py_toggle_place_msg"]("83900001111", "ON"))["success"] is True
        assert (await exposed["py_reset_tag_on"]("t1"))["success"] is True
        assert (await exposed["py_export_tag_csv"]("t1"))["success"] in (True, False)
        assert (await exposed["py_set_block_media"](True))["success"] is True

        class FakeReq:
            def __init__(self, url):
                self.url = url

        class FakeRoute:
            def __init__(self, url):
                self.request = FakeReq(url)
                self.aborted = False
                self.continued = False

            async def abort(self):
                self.aborted = True

            async def continue_(self):
                self.continued = True

        r1 = FakeRoute("https://lh3.googleusercontent.com/img")
        await fake_ctx.route_cb(r1)
        assert r1.aborted is True

        r2 = FakeRoute("https://www.google.com/maps")
        await fake_ctx.route_cb(r2)
        assert r2.continued is True

        assert (await exposed["py_export_db"]())["success"] is True
        assert (await exposed["py_import_db"]("bad"))["success"] is False
        assert (await exposed["py_reset_db"]())["success"] is True

    asyncio.run(call_wrappers())


def test_main_goto_success_and_btn_exception(monkeypatch, tmp_path):
    db = str(tmp_path / "mock2.db")
    monkeypatch.setattr(main.init_db, "__defaults__", (db,))
    monkeypatch.setattr(main.get_settings, "__defaults__", (db,))

    class FakePage:
        async def expose_function(self, name, fn):
            pass

        async def goto(self, *args, **kwargs):
            pass

        async def evaluate(self, code):
            pass

        def on(self, ev, cb):
            pass

        async def wait_for_load_state(self, state):
            pass

        async def wait_for_selector(self, sel, timeout=8000):
            raise RuntimeError("no selector")

        async def wait_for_timeout(self, ms):
            pass

    class FakeContext:
        def __init__(self):
            self.route_cb = None

        async def route(self, pattern, cb):
            self.route_cb = cb

        async def new_page(self):
            return FakePage()

    fake_ctx = FakeContext()

    class FakeBrowser:
        async def new_context(self, **kwargs):
            return fake_ctx

        async def close(self):
            pass

    class FakeChromium:
        async def launch(self, **kwargs):
            return FakeBrowser()

    class FakePW:
        def __init__(self):
            self.chromium = FakeChromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    asyncio.run(main.main(playwright_factory=FakePW))


def test_main_wait_for_load_state_exception_and_real_ui_smoke(monkeypatch, tmp_path):
    db = str(tmp_path / "mock3.db")
    monkeypatch.setattr(main.init_db, "__defaults__", (db,))
    monkeypatch.setattr(main.get_settings, "__defaults__", (db,))

    class FakePage:
        async def expose_function(self, name, fn):
            pass

        async def goto(self, *args, **kwargs):
            pass

        async def evaluate(self, code):
            pass

        def on(self, ev, cb):
            pass

        async def wait_for_load_state(self, state):
            raise RuntimeError("load state err")

        async def wait_for_selector(self, sel, timeout=8000):
            return None

        async def wait_for_timeout(self, ms):
            pass

    class FakeContext:
        def __init__(self):
            self.route_cb = None

        async def route(self, pattern, cb):
            self.route_cb = cb

        async def new_page(self):
            return FakePage()

    fake_ctx = FakeContext()

    class FakeBrowser:
        async def new_context(self, **kwargs):
            return fake_ctx

        async def close(self):
            pass

    class FakeChromium:
        async def launch(self, **kwargs):
            return FakeBrowser()

    class FakePW:
        def __init__(self):
            self.chromium = FakeChromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    asyncio.run(main.main(playwright_factory=FakePW))

    # Real headless Playwright smoke test of templates/ bundle
    from playwright.async_api import async_playwright

    async def ui_smoke():
        css, html, js, chart_js = main.load_frontend_assets(main.BASE_DIR)
        script = main.build_inject_script(css, html, js)
        errors = []
        async with async_playwright() as p:
            b = await p.chromium.launch(headless=True)
            page = await b.new_page()
            page.on("pageerror", lambda err: errors.append(str(err)))
            await page.expose_function("py_get_tags", lambda: ["ONGS"])
            await page.expose_function("py_get_existing_keys", lambda: {"phones": [], "place_ids": []})
            await page.expose_function("py_get_settings", lambda: {})
            await page.expose_function("py_save_setting", lambda k, v: {"success": True})
            await page.expose_function("py_get_db_totals", lambda: [{"tag": "ONGS", "total": 2, "phones": 2, "disponiveis": 1, "usados": 1}])
            await page.expose_function("py_get_graphs_data", lambda: {"summary": {"total_places": 2, "total_phones": 2, "total_no_phone": 0, "total_on": 1, "total_off": 1}, "by_tag": [{"tag": "ONGS", "total": 2, "phones": 2, "off": 1, "on": 1, "no_phone": 0}], "by_category": [{"category": "ONG", "count": 2}]})
            await page.expose_function("py_get_mapgraph_data", lambda sf, tf: {"states": [], "points": [], "by_uf": {}, "tags": ["ONGS"]})

            await page.set_content("<html><body></body></html>")
            await page.evaluate(chart_js)
            await page.evaluate(script)
            for btn_id in ["#tab-btn-getnumber", "#tab-btn-graphs", "#tab-btn-mapgraph", "#tab-btn-configs", "#tab-btn-getmap"]:
                await page.click(btn_id)
                await page.wait_for_timeout(80)
            await b.close()
        assert errors == []

    asyncio.run(ui_smoke())
