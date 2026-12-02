import asyncio
import base64
import csv
import io
import json
import os
import shutil
import sqlite3
import sys
from playwright.async_api import async_playwright

__version__ = "1.0.0"

BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
APP_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else BUNDLE_DIR
BASE_DIR = BUNDLE_DIR
DEFAULT_DB_PATH = os.path.join(APP_DIR, "db", "getmap.db")
DEFAULT_STATES_PATH = os.path.join(BUNDLE_DIR, "static", "brazil_states.json")
_STATES_CACHE = {}
MAPS_URL = (
    "https://www.google.com/maps/search/ongs/@-7.1160838,-35.5586888,8.61z"
    "?entry=ttu&g_ep=EgoyMDI2MTExMC4wIKXMDSoASAFQAw%3D%3D&force=tt"
)

DDD_TO_UF = {
    "11": "SP", "12": "SP", "13": "SP", "14": "SP", "15": "SP",
    "16": "SP", "17": "SP", "18": "SP", "19": "SP",
    "21": "RJ", "22": "RJ", "24": "RJ", "27": "ES", "28": "ES",
    "31": "MG", "32": "MG", "33": "MG", "34": "MG", "35": "MG", "37": "MG", "38": "MG",
    "41": "PR", "42": "PR", "43": "PR", "44": "PR", "45": "PR", "46": "PR",
    "47": "SC", "48": "SC", "49": "SC",
    "51": "RS", "53": "RS", "54": "RS", "55": "RS",
    "61": "DF", "62": "GO", "63": "TO", "64": "GO",
    "65": "MT", "66": "MT", "67": "MS", "68": "AC", "69": "RO",
    "71": "BA", "73": "BA", "74": "BA", "75": "BA", "77": "BA", "79": "SE",
    "81": "PE", "82": "AL", "83": "PB", "84": "RN", "85": "CE",
    "86": "PI", "87": "PE", "88": "CE", "89": "PI",
    "91": "PA", "92": "AM", "93": "PA", "94": "PA", "95": "RR",
    "96": "AP", "97": "AM", "98": "MA", "99": "MA",
}


def init_db(db_path=DEFAULT_DB_PATH):
    """Initialize SQLite tables, directories, and default tags."""
    db_dir = os.path.dirname(os.path.abspath(db_path))
    os.makedirs(db_dir, exist_ok=True)
    if db_path == DEFAULT_DB_PATH:
        os.makedirs(os.path.join(APP_DIR, "exports"), exist_ok=True)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tags (
            name TEXT PRIMARY KEY,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS places (
            phone TEXT PRIMARY KEY,
            tag TEXT,
            title TEXT,
            category TEXT,
            address TEXT,
            rating TEXT,
            latitude TEXT,
            longitude TEXT,
            place_id TEXT,
            url TEXT,
            msg TEXT DEFAULT 'OFF',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (tag) REFERENCES tags(name)
        )
    """)
    try:
        cursor.execute("ALTER TABLE places ADD COLUMN msg TEXT DEFAULT 'OFF'")
    except sqlite3.OperationalError:
        pass
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_places_tag_msg ON places(tag, msg)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_places_place_id ON places(place_id)")
    cursor.execute("INSERT OR IGNORE INTO tags (name) VALUES ('padaria')")
    cursor.execute("INSERT OR IGNORE INTO tags (name) VALUES ('ongs_pb')")
    conn.commit()
    conn.close()


def get_tags(db_path=DEFAULT_DB_PATH):
    """Return sorted list of tag names."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM tags ORDER BY name ASC")
        tags = [row[0] for row in cursor.fetchall()]
        conn.close()
        return tags
    except Exception:
        return []


def add_tag(tag_name, db_path=DEFAULT_DB_PATH):
    """Create a new tag in the tags table."""
    tag_name = (tag_name or "").strip()
    if not tag_name:
        return {"success": False, "msg": "Nome da tag vazio."}
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag_name,))
        conn.commit()
        conn.close()
        return {"success": True, "msg": f"Tag '{tag_name}' criada!"}
    except Exception as e:
        return {"success": False, "msg": str(e)}


def commit_tag_items(items, tag, db_path=DEFAULT_DB_PATH):
    """Insert new places for a tag without duplicating existing phones or place_ids."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag,))
        saved = 0
        skipped = 0
        saved_phones = []
        saved_place_ids = []
        for it in items:
            phone = (it.get("phone") or "").strip()
            place_id = (it.get("place_id") or "").strip()
            if not phone:
                phone = f"SEM_NUM_{place_id or abs(hash(it.get('url')))}"

            if place_id:
                cursor.execute(
                    "SELECT 1 FROM places WHERE phone = ? OR place_id = ? LIMIT 1",
                    (phone, place_id),
                )
            else:
                cursor.execute("SELECT 1 FROM places WHERE phone = ? LIMIT 1", (phone,))

            if cursor.fetchone():
                skipped += 1
                continue

            cursor.execute(
                """
                INSERT OR IGNORE INTO places (phone, tag, title, category, address, rating, latitude, longitude, place_id, url)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    phone,
                    tag,
                    it.get("title", ""),
                    it.get("category", ""),
                    it.get("address", ""),
                    it.get("rating", ""),
                    it.get("latitude", ""),
                    it.get("longitude", ""),
                    place_id,
                    it.get("url", ""),
                ),
            )
            saved += 1
            saved_phones.append(phone)
            if place_id:
                saved_place_ids.append(place_id)
        conn.commit()
        conn.close()
        msg = f"{saved} novos salvos na tag '{tag}'!"
        if skipped > 0:
            msg += f" ({skipped} ja existentes ignorados)"
        return {
            "success": True,
            "saved": saved,
            "skipped": skipped,
            "saved_phones": saved_phones,
            "saved_place_ids": saved_place_ids,
            "msg": msg,
        }
    except Exception as e:
        return {"success": False, "msg": str(e)}


def get_db_totals(db_path=DEFAULT_DB_PATH):
    """Return aggregated counts per tag."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT tag, COUNT(*) as total,
                   COUNT(CASE WHEN phone NOT LIKE 'SEM_NUM_%' THEN 1 END) as telefones,
                   COUNT(CASE WHEN phone NOT LIKE 'SEM_NUM_%' AND (msg = 'OFF' OR msg IS NULL) THEN 1 END) as disponiveis,
                   COUNT(CASE WHEN phone NOT LIKE 'SEM_NUM_%' AND msg = 'ON' THEN 1 END) as usados
            FROM places
            GROUP BY tag
            ORDER BY telefones DESC
        """)
        rows = [
            {
                "tag": r[0],
                "total": r[1],
                "phones": r[2],
                "disponiveis": r[3],
                "usados": r[4],
            }
            for r in cursor.fetchall()
        ]
        conn.close()
        return rows
    except Exception:
        return []


def export_tag_html(
    tag_name,
    quantity,
    only_off=True,
    fmt=None,
    db_path=DEFAULT_DB_PATH,
    downloads_dir=None,
    local_output_path=None,
):
    """Export phone numbers of a tag to numbers.html and mark them as ON."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        if not fmt:
            cursor.execute("SELECT value FROM settings WHERE key = 'html_format'")
            row_fmt = cursor.fetchone()
            fmt = row_fmt[0] if row_fmt else "plain"

        query = """
            SELECT phone, title, category, address
            FROM places
            WHERE tag = ? AND phone NOT LIKE 'SEM_NUM_%'
        """
        params = [tag_name]
        if only_off:
            query += " AND (msg = 'OFF' OR msg IS NULL)"
        query += " ORDER BY created_at ASC"

        if quantity and quantity > 0:
            query += f" LIMIT {int(quantity)}"

        cursor.execute(query, params)
        records = cursor.fetchall()

        if not records:
            conn.close()
            return {"success": False, "msg": f"Nenhum número disponível para exportar na tag '{tag_name}'."}

        phones_to_update = [r[0] for r in records]
        placeholders = ",".join("?" * len(phones_to_update))
        cursor.execute(f"UPDATE places SET msg = 'ON' WHERE phone IN ({placeholders})", phones_to_update)
        conn.commit()
        conn.close()

        if fmt == "whatsapp":
            items_li = "".join(
                f'        <li><a href="https://wa.me/55{phone}" target="_blank">+55 {phone}</a></li>\n'
                for phone, _, _, _ in records
            )
            html_content = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <title>WhatsApp List - {tag_name}</title>
    <style>
        body {{ font-family: system-ui, sans-serif; line-height: 1.8; padding: 20px; background: #0d0e10; color: #e5e5e5; }}
        h2 {{ font-size: 20px; }}
        ol {{ padding-left: 24px; }}
        li {{ padding: 4px 0; }}
        a {{ color: #2ecc71; text-decoration: none; cursor: pointer; }}
        a:visited, a.clicked {{ color: #f87171; text-decoration: line-through; }}
        a:hover {{ text-decoration: underline; }}
    </style>
</head>
<body>
    <h2>Numbers list - {tag_name}</h2>
    <ol>
{items_li}    </ol>
    <script>
        (function() {{
            const KEY = "wa_clicked_" + location.pathname;
            let clicked = new Set();
            try {{ clicked = new Set(JSON.parse(localStorage.getItem(KEY) || "[]")); }} catch (e) {{}}
            document.querySelectorAll("a").forEach((a) => {{
                if (clicked.has(a.href)) a.classList.add("clicked");
                a.addEventListener("click", () => {{
                    clicked.add(a.href);
                    a.classList.add("clicked");
                    try {{ localStorage.setItem(KEY, JSON.stringify([...clicked])); }} catch (e) {{}}
                }});
            }});
        }})();
    </script>
</body>
</html>"""
        else:
            items_li = "".join(f"<li>{phone}</li>\n" for phone, _, _, _ in records)
            html_content = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <title>numbers</title>
</head>
<body>
    <ol>
{items_li}    </ol>
</body>
</html>"""

        exports_dir = os.path.join(APP_DIR, "exports")
        os.makedirs(exports_dir, exist_ok=True)
        output_path = local_output_path or os.path.join(exports_dir, "numbers.html")
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        dl_dir = downloads_dir or os.path.expanduser("~/Downloads")
        os.makedirs(dl_dir, exist_ok=True)
        dl_path = os.path.join(dl_dir, "numbers.html")
        with open(dl_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        return {
            "success": True,
            "count": len(records),
            "filename": "numbers.html",
            "filepath": dl_path,
            "html": html_content,
            "msg": f"{len(records)} números salvos em ~/Downloads/numbers.html e marcados como ON!",
        }
    except Exception as e:
        return {"success": False, "msg": str(e)}


def reset_db(db_path=DEFAULT_DB_PATH):
    """Delete all rows from places table."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM places")
        conn.commit()
        conn.close()
        return {"success": True, "msg": "Banco resetado! Todos os locais foram removidos."}
    except Exception as e:
        return {"success": False, "msg": str(e)}


def export_db(db_path=DEFAULT_DB_PATH, downloads_dir=None):
    """Copy SQLite database to Downloads and return base64 payload."""
    try:
        dl_dir = downloads_dir or os.path.expanduser("~/Downloads")
        os.makedirs(dl_dir, exist_ok=True)
        dest_path = os.path.join(dl_dir, "getmap_backup.db")
        shutil.copy2(db_path, dest_path)
        with open(db_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        return {
            "success": True,
            "b64": b64,
            "filename": "getmap_backup.db",
            "msg": "Banco exportado para ~/Downloads/getmap_backup.db!",
        }
    except Exception as e:
        return {"success": False, "msg": str(e)}


def import_db(b64_data, db_path=DEFAULT_DB_PATH, tmp_path=None):
    """Merge places and tags from an uploaded base64 SQLite database."""
    tmp = tmp_path or os.path.join(APP_DIR, "db", "getmap_import_tmp.db")
    try:
        if "," in b64_data:
            b64_data = b64_data.split(",", 1)[1]
        raw = base64.b64decode(b64_data)
        with open(tmp, "wb") as f:
            f.write(raw)

        src = sqlite3.connect(tmp)
        src_cur = src.cursor()
        src_cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='places'")
        if not src_cur.fetchone():
            src.close()
            return {"success": False, "msg": "Arquivo invalido: tabela 'places' nao encontrada."}

        src_cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='tags'")
        src_tags = []
        if src_cur.fetchone():
            src_cur.execute("SELECT name FROM tags")
            src_tags = [r[0] for r in src_cur.fetchall() if r[0]]

        src_cur.execute("PRAGMA table_info(places)")
        cols = [r[1] for r in src_cur.fetchall()]
        want_cols = [
            "phone", "tag", "title", "category", "address",
            "rating", "latitude", "longitude", "place_id", "url", "msg",
        ]
        avail_cols = [c for c in want_cols if c in cols]
        if "phone" not in avail_cols:
            src.close()
            return {"success": False, "msg": "Tabela 'places' sem coluna 'phone'."}

        src_cur.execute(f"SELECT {', '.join(avail_cols)} FROM places")
        rows = src_cur.fetchall()
        src.close()

        dst = sqlite3.connect(db_path)
        dst_cur = dst.cursor()
        for t in src_tags:
            dst_cur.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (t,))

        imported = 0
        skipped = 0
        placeholders = ",".join("?" * len(avail_cols))
        col_list = ", ".join(avail_cols)
        tag_idx = avail_cols.index("tag")

        for row in rows:
            if row[tag_idx]:
                dst_cur.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (row[tag_idx],))
            dst_cur.execute(f"INSERT OR IGNORE INTO places ({col_list}) VALUES ({placeholders})", row)
            if dst_cur.rowcount > 0:
                imported += 1
            else:
                skipped += 1

        dst.commit()
        dst.close()
        return {
            "success": True,
            "msg": f"Importacao concluida: {imported} novos registros, {skipped} ja existentes ignorados.",
        }
    except Exception as e:
        return {"success": False, "msg": str(e)}
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def get_existing_keys(db_path=DEFAULT_DB_PATH):
    """Return existing real phone numbers and place_ids for deduplication."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT phone, place_id FROM places")
        phones = []
        place_ids = []
        for p_val, pid_val in cursor.fetchall():
            if p_val and not str(p_val).startswith("SEM_NUM_"):
                phones.append(p_val)
            if pid_val:
                place_ids.append(pid_val)
        conn.close()
        return {"phones": phones, "place_ids": place_ids}
    except Exception:
        return {"phones": [], "place_ids": []}


def get_graphs_data(db_path=DEFAULT_DB_PATH):
    """Return summary, per-tag breakdown, and top categories for Chart.js."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                COUNT(*),
                COUNT(CASE WHEN phone NOT LIKE 'SEM_NUM_%' THEN 1 END),
                COUNT(CASE WHEN phone LIKE 'SEM_NUM_%' THEN 1 END),
                COUNT(CASE WHEN phone NOT LIKE 'SEM_NUM_%' AND msg = 'ON' THEN 1 END),
                COUNT(CASE WHEN phone NOT LIKE 'SEM_NUM_%' AND (msg = 'OFF' OR msg IS NULL) THEN 1 END)
            FROM places
        """)
        s = cursor.fetchone() or (0, 0, 0, 0, 0)
        summary = {
            "total_places": s[0] or 0,
            "total_phones": s[1] or 0,
            "total_no_phone": s[2] or 0,
            "total_on": s[3] or 0,
            "total_off": s[4] or 0,
        }

        cursor.execute("""
            SELECT tag,
                   COUNT(*) as total,
                   COUNT(CASE WHEN phone NOT LIKE 'SEM_NUM_%' THEN 1 END) as phones,
                   COUNT(CASE WHEN phone NOT LIKE 'SEM_NUM_%' AND (msg = 'OFF' OR msg IS NULL) THEN 1 END) as off_cnt,
                   COUNT(CASE WHEN phone NOT LIKE 'SEM_NUM_%' AND msg = 'ON' THEN 1 END) as on_cnt
            FROM places
            GROUP BY tag
            ORDER BY total DESC
        """)
        by_tag = [
            {
                "tag": r[0] or "sem_tag",
                "total": r[1],
                "phones": r[2],
                "off": r[3],
                "on": r[4],
                "no_phone": r[1] - r[2],
            }
            for r in cursor.fetchall()
        ]

        cursor.execute("""
            SELECT COALESCE(NULLIF(TRIM(category), ''), 'Sem categoria') as cat, COUNT(*) as cnt
            FROM places
            GROUP BY cat
            ORDER BY cnt DESC
            LIMIT 6
        """)
        by_category = [{"category": r[0], "count": r[1]} for r in cursor.fetchall()]

        conn.close()
        return {"summary": summary, "by_tag": by_tag, "by_category": by_category}
    except Exception:
        return {
            "summary": {"total_places": 0, "total_phones": 0, "total_no_phone": 0, "total_on": 0, "total_off": 0},
            "by_tag": [],
            "by_category": [],
        }


def load_states_cached(states_path=DEFAULT_STATES_PATH):
    """Load and cache Brazil state polygons in memory."""
    if states_path in _STATES_CACHE:
        return _STATES_CACHE[states_path]
    if os.path.exists(states_path):
        with open(states_path, "r", encoding="utf-8") as sf:
            data = json.load(sf)
        _STATES_CACHE[states_path] = data
        return data
    return []


def get_mapgraph_data(status_filter="ALL", tag_filter="ALL", db_path=DEFAULT_DB_PATH, states_path=DEFAULT_STATES_PATH):
    """Return Brazil state polygons, coordinate pins, and DDD state counts."""
    try:
        states = load_states_cached(states_path)

        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT tag FROM places WHERE tag IS NOT NULL AND tag != '' ORDER BY tag ASC")
        avail_tags = [r[0] for r in cursor.fetchall()]

        query = "SELECT phone, title, tag, msg, latitude, longitude FROM places WHERE 1=1"
        params = []
        if status_filter == "OFF":
            query += " AND phone NOT LIKE 'SEM_NUM_%' AND (msg = 'OFF' OR msg IS NULL)"
        elif status_filter == "ON":
            query += " AND phone NOT LIKE 'SEM_NUM_%' AND msg = 'ON'"
        if tag_filter and tag_filter != "ALL":
            query += " AND tag = ?"
            params.append(tag_filter)
        cursor.execute(query, params)

        points = []
        by_uf = {}
        for phone, title, tag, msg, lat_s, lng_s in cursor.fetchall():
            is_real_phone = bool(phone and not str(phone).startswith("SEM_NUM_"))
            uf = ""
            if is_real_phone and len(str(phone)) >= 2:
                uf = DDD_TO_UF.get(str(phone)[:2], "")
            if uf:
                if uf not in by_uf:
                    by_uf[uf] = {"total": 0, "phones": 0, "off": 0, "on": 0}
                by_uf[uf]["total"] += 1
                by_uf[uf]["phones"] += 1
                if msg == "ON":
                    by_uf[uf]["on"] += 1
                else:
                    by_uf[uf]["off"] += 1
            try:
                lat = float(lat_s)
                lng = float(lng_s)
                if -35.0 <= lat <= 6.0 and -75.0 <= lng <= -32.0:
                    points.append({
                        "lat": lat,
                        "lng": lng,
                        "phone": phone if is_real_phone else "",
                        "title": title or "",
                        "tag": tag or "",
                        "msg": msg or "OFF",
                        "uf": uf,
                    })
            except (TypeError, ValueError):
                pass
        conn.close()
        return {"states": states, "points": points, "by_uf": by_uf, "tags": avail_tags}
    except Exception:
        return {"states": [], "points": [], "by_uf": {}, "tags": []}


def get_settings(db_path=DEFAULT_DB_PATH):
    """Load persisted settings dictionary."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT key, value FROM settings")
        res = {k: v for k, v in cursor.fetchall()}
        conn.close()
        return res
    except Exception:
        return {}


def save_setting(key, value, db_path=DEFAULT_DB_PATH):
    """Persist a single setting key-value pair."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (str(key), str(value)))
        conn.commit()
        conn.close()
        return {"success": True}
    except Exception as e:
        return {"success": False, "msg": str(e)}


def get_tag_places(tag_name, db_path=DEFAULT_DB_PATH):
    """Return places with real phone numbers for a given tag."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT phone, title, category, address, COALESCE(msg, 'OFF')
            FROM places
            WHERE tag = ? AND phone NOT LIKE 'SEM_NUM_%'
            ORDER BY created_at DESC
            """,
            (tag_name,),
        )
        rows = [
            {"phone": r[0], "title": r[1] or "", "category": r[2] or "", "address": r[3] or "", "msg": r[4]}
            for r in cursor.fetchall()
        ]
        conn.close()
        return rows
    except Exception:
        return []


def toggle_place_msg(phone, new_msg, db_path=DEFAULT_DB_PATH):
    """Update msg status (ON/OFF) for a specific phone."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("UPDATE places SET msg = ? WHERE phone = ?", (new_msg, phone))
        conn.commit()
        conn.close()
        return {"success": True}
    except Exception as e:
        return {"success": False, "msg": str(e)}


def reset_tag_on(tag_name, db_path=DEFAULT_DB_PATH):
    """Reset all ON phones of a tag back to OFF."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("UPDATE places SET msg = 'OFF' WHERE tag = ? AND msg = 'ON'", (tag_name,))
        updated = cursor.rowcount
        conn.commit()
        conn.close()
        return {"success": True, "msg": f"{updated} números da tag '{tag_name}' voltaram para OFF."}
    except Exception as e:
        return {"success": False, "msg": str(e)}


def export_tag_csv(tag_name, db_path=DEFAULT_DB_PATH, downloads_dir=None):
    """Export all places of a tag to CSV in Downloads."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT title, phone, category, address, rating, latitude, longitude, COALESCE(msg, 'OFF'), url
            FROM places
            WHERE tag = ?
            ORDER BY created_at ASC
            """,
            (tag_name,),
        )
        rows = cursor.fetchall()
        conn.close()
        if not rows:
            return {"success": False, "msg": f"Nenhum dado na tag '{tag_name}'."}

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Nome", "Telefone", "Categoria", "Endereco", "Avaliacao", "Latitude", "Longitude", "Status", "URL"])
        for r in rows:
            writer.writerow(r)
        csv_text = buf.getvalue()
        filename = f"{tag_name}_locais.csv"
        dl_dir = downloads_dir or os.path.expanduser("~/Downloads")
        os.makedirs(dl_dir, exist_ok=True)
        with open(os.path.join(dl_dir, filename), "w", encoding="utf-8-sig") as f:
            f.write(csv_text)
        return {"success": True, "csv": csv_text, "filename": filename, "msg": f"CSV salvo em ~/Downloads/{filename}!"}
    except Exception as e:
        return {"success": False, "msg": str(e)}


def load_frontend_assets(base_dir=BASE_DIR):
    """Load CSS, HTML, JS templates and Chart.js bundle."""
    templates_dir = os.path.join(base_dir, "templates")
    with open(os.path.join(templates_dir, "panel.css"), "r", encoding="utf-8") as f:
        css_text = f.read()
    with open(os.path.join(templates_dir, "panel.html"), "r", encoding="utf-8") as f:
        html_text = f.read()
    with open(os.path.join(templates_dir, "panel.js"), "r", encoding="utf-8") as f:
        js_text = f.read()

    chart_js_path = os.path.join(base_dir, "static", "chart.umd.min.js")
    chart_js_code = ""
    if os.path.exists(chart_js_path):
        with open(chart_js_path, "r", encoding="utf-8") as cf:
            chart_js_code = cf.read()

    return css_text, html_text, js_text, chart_js_code


def build_inject_script(css_text, html_text, js_text):
    """Build self-contained JS injection function from template assets."""
    css_json = json.dumps(css_text)
    html_json = json.dumps(html_text)
    return f"""() => {{
        if (document.getElementById('kiosk-custom-panel')) return;
        if (!document.getElementById('kiosk-ui-styles')) {{
            const uiStyle = document.createElement('style');
            uiStyle.id = 'kiosk-ui-styles';
            uiStyle.textContent = {css_json};
            document.head.appendChild(uiStyle);
        }}
        const panel = document.createElement('div');
        panel.id = 'kiosk-custom-panel';
        panel.innerHTML = {html_json};
        document.body.appendChild(panel);
        {js_text}
    }}"""


async def open_numbers_tab(context, html_content):
    """Open a new browser tab displaying exported HTML."""
    try:
        new_tab = await context.new_page()
        await new_tab.set_content(html_content)
        return {"success": True}
    except Exception as e:
        return {"success": False, "msg": str(e)}


async def scroll_results_down(page, steps=5):
    """Simulate mouse wheel scrolling on the Google Maps results feed."""
    try:
        feed_box = await page.evaluate("""
            () => {
                const feed = document.querySelector('div[role="feed"]') || document.querySelector('.m6QErb.DxyBCb');
                if (!feed) return null;
                const rect = feed.getBoundingClientRect();
                return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
            }
        """)
        if feed_box:
            await page.mouse.move(feed_box["x"], feed_box["y"])
        for _ in range(steps):
            await page.mouse.wheel(0, 1000)
            await asyncio.sleep(0.15)
        return {"success": True}
    except Exception as e:
        return {"success": False, "msg": str(e)}


def should_block_media_url(url):
    """Return True for heavy Google Maps card thumbnail/streetview URLs."""
    return "lh3.googleusercontent.com" in url or "streetviewpixels" in url


async def main(playwright_factory=async_playwright):
    """Launch Playwright Chromium, expose RPC functions, and inject UI."""
    if getattr(sys, "frozen", False):  # pragma: no cover
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")
    init_db()
    css_text, html_text, js_text, chart_js_code = load_frontend_assets()
    inject_html_modal = build_inject_script(css_text, html_text, js_text)
    saved_init_settings = get_settings()
    block_media_state = [saved_init_settings.get("block_media", "0") == "1"]
    downloads_dir = os.path.expanduser("~/Downloads")
    os.makedirs(downloads_dir, exist_ok=True)

    async with playwright_factory() as p:
        browser = await p.chromium.launch(
            headless=False,
            downloads_path=downloads_dir,
            args=[
                "--start-maximized",
                "--no-default-browser-check",
                "--disable-infobars",
                "--ignore-gpu-blocklist",
                "--enable-gpu-rasterization",
                "--enable-zero-copy",
                "--enable-accelerated-2d-canvas",
            ],
        )
        context = await browser.new_context(no_viewport=True, accept_downloads=True)

        async def route_handler(route):
            if block_media_state[0] and should_block_media_url(route.request.url):
                await route.abort()
            else:
                await route.continue_()

        if hasattr(context, "route"):
            await context.route("**/*", route_handler)

        page = await context.new_page()

        async def py_get_tags():
            return get_tags()

        async def py_add_tag(tag_name):
            return add_tag(tag_name)

        async def py_commit_tag_items(items, tag):
            return commit_tag_items(items, tag)

        async def py_get_db_totals():
            return get_db_totals()

        async def py_export_tag_html(tag_name, quantity, only_off=True, fmt=None):
            return export_tag_html(tag_name, quantity, only_off=only_off, fmt=fmt)

        async def py_open_numbers_tab(html_content):
            return await open_numbers_tab(context, html_content)

        async def py_scroll_results_down(steps=5):
            return await scroll_results_down(page, steps=steps)

        async def py_reset_db():
            return reset_db()

        async def py_export_db():
            return export_db()

        async def py_import_db(b64_data):
            return import_db(b64_data)

        async def py_get_existing_keys():
            return get_existing_keys()

        async def py_get_graphs_data():
            return get_graphs_data()

        async def py_get_mapgraph_data(status_filter="ALL", tag_filter="ALL"):
            return get_mapgraph_data(status_filter=status_filter, tag_filter=tag_filter)

        async def py_get_settings():
            return get_settings()

        async def py_save_setting(key, value):
            return save_setting(key, value)

        async def py_get_tag_places(tag_name):
            return get_tag_places(tag_name)

        async def py_toggle_place_msg(phone, new_msg):
            return toggle_place_msg(phone, new_msg)

        async def py_reset_tag_on(tag_name):
            return reset_tag_on(tag_name)

        async def py_export_tag_csv(tag_name):
            return export_tag_csv(tag_name)

        async def py_set_block_media(enabled):
            block_media_state[0] = bool(enabled)
            return {"success": True}

        await page.expose_function("py_get_tags", py_get_tags)
        await page.expose_function("py_add_tag", py_add_tag)
        await page.expose_function("py_commit_tag_items", py_commit_tag_items)
        await page.expose_function("py_get_db_totals", py_get_db_totals)
        await page.expose_function("py_export_tag_html", py_export_tag_html)
        await page.expose_function("py_open_numbers_tab", py_open_numbers_tab)
        await page.expose_function("py_scroll_results_down", py_scroll_results_down)
        await page.expose_function("py_reset_db", py_reset_db)
        await page.expose_function("py_export_db", py_export_db)
        await page.expose_function("py_import_db", py_import_db)
        await page.expose_function("py_get_existing_keys", py_get_existing_keys)
        await page.expose_function("py_get_graphs_data", py_get_graphs_data)
        await page.expose_function("py_get_mapgraph_data", py_get_mapgraph_data)
        await page.expose_function("py_get_settings", py_get_settings)
        await page.expose_function("py_save_setting", py_save_setting)
        await page.expose_function("py_get_tag_places", py_get_tag_places)
        await page.expose_function("py_toggle_place_msg", py_toggle_place_msg)
        await page.expose_function("py_reset_tag_on", py_reset_tag_on)
        await page.expose_function("py_export_tag_csv", py_export_tag_csv)
        await page.expose_function("py_set_block_media", py_set_block_media)

        try:
            await page.goto(MAPS_URL, wait_until="domcontentloaded", timeout=60000)
        except Exception:
            pass

        async def inject_all():
            try:
                if chart_js_code:
                    await page.evaluate(chart_js_code)
                await page.evaluate(inject_html_modal)
            except Exception:
                pass

        page.on("load", lambda _: asyncio.create_task(inject_all()))

        try:
            await page.wait_for_load_state("domcontentloaded")
            await inject_all()
        except Exception:
            pass

        try:
            saved_settings = get_settings()
            if saved_settings.get("auto_pan", "1") == "1":
                btn = await page.wait_for_selector(
                    'button[role="checkbox"][aria-checked="false"]:has-text("Atualizar resultados ao mover o mapa")',
                    timeout=8000,
                )
                if btn:
                    await btn.click()
        except Exception:
            pass

        try:
            await page.wait_for_timeout(3600000)
        except Exception:
            pass
        finally:
            await browser.close()


if __name__ == "__main__":  # pragma: no cover
    asyncio.run(main())
