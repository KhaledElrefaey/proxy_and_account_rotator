from fastapi import FastAPI, Depends, HTTPException, Security, Query
from fastapi.security.api_key import APIKeyHeader
from fastapi.responses import FileResponse
from pydantic import BaseModel
import sqlite3, time
from pathlib import Path
from typing import Optional
import os
from dotenv import load_dotenv

load_dotenv()

class BaseRotator:
    TABLE_NAME = ""
    COLUMN_NAME = ""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=30, isolation_level=None)
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.execute(f"""
                CREATE TABLE IF NOT EXISTS {self.TABLE_NAME} (
                    {self.COLUMN_NAME} TEXT PRIMARY KEY,
                    status TEXT NOT NULL CHECK(status IN ('active','inactive')) DEFAULT 'active',
                    last_used INTEGER DEFAULT 0
                )
            """)
            conn.execute(f"""
                CREATE INDEX IF NOT EXISTS idx_{self.TABLE_NAME}
                ON {self.TABLE_NAME}(status, last_used);
            """)

    def load_from_txt(self, txt_path: str):
        path = Path(txt_path)
        if not path.exists():
            raise FileNotFoundError(f"{self.TABLE_NAME} file not found: {txt_path}")

        lines = path.read_text().splitlines()
        items = [l.strip() for l in lines if l.strip() and not l.startswith("#")]

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            for item in items:
                conn.execute(
                    f"INSERT OR IGNORE INTO {self.TABLE_NAME} VALUES (?, 'active', 0)",
                    (item,)
                )
            conn.execute(f"UPDATE {self.TABLE_NAME} SET status='active';")
            conn.execute("COMMIT;")

    def get_fresh(self):
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")

            row = conn.execute(f"""
                SELECT {self.COLUMN_NAME}
                FROM {self.TABLE_NAME}
                WHERE status='active'
                ORDER BY last_used ASC
                LIMIT 1
            """).fetchone()

            if row is None:
                conn.execute(f"UPDATE {self.TABLE_NAME} SET status='active';")
                row = conn.execute(f"""
                    SELECT {self.COLUMN_NAME}
                    FROM {self.TABLE_NAME}
                    WHERE status='active'
                    ORDER BY last_used ASC
                    LIMIT 1
                """).fetchone()

            if row is None:
                raise RuntimeError(f"No data in {self.TABLE_NAME}")

            value = row[0]
            now = int(time.time())

            conn.execute(f"""
                UPDATE {self.TABLE_NAME}
                SET status='inactive', last_used=?
                WHERE {self.COLUMN_NAME}=?
            """, (now, value))

            conn.execute("COMMIT;")
            return value

    def list_items(self, offset=0, limit=50, search=None, status_filter=None):
        where_clauses = []
        params = []
        if search:
            where_clauses.append(f"{self.COLUMN_NAME} LIKE ?")
            params.append(f"%{search}%")
        if status_filter and status_filter != "all":
            where_clauses.append("status = ?")
            params.append(status_filter)
        where = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""

        with self._connect() as conn:
            items = conn.execute(f"""
                SELECT {self.COLUMN_NAME}, status, last_used
                FROM {self.TABLE_NAME}
                {where}
                ORDER BY last_used ASC
                LIMIT ? OFFSET ?
            """, (*params, limit, offset)).fetchall()

            count = conn.execute(f"""
                SELECT COUNT(*) FROM {self.TABLE_NAME} {where}
            """, params).fetchone()[0]

        return [
            {"value": row[0], "status": row[1], "last_used": row[2]}
            for row in items
        ], count

    def get_item(self, value):
        with self._connect() as conn:
            row = conn.execute(f"""
                SELECT {self.COLUMN_NAME}, status, last_used
                FROM {self.TABLE_NAME}
                WHERE {self.COLUMN_NAME}=?
            """, (value,)).fetchone()
        if not row:
            return None
        return {"value": row[0], "status": row[1], "last_used": row[2]}

    def add_item(self, value):
        with self._connect() as conn:
            try:
                conn.execute(f"""
                    INSERT INTO {self.TABLE_NAME} VALUES (?, 'active', 0)
                """, (value,))
            except sqlite3.IntegrityError:
                raise ValueError(f"'{value}' already exists")

    def add_items(self, values):
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            added = 0
            skipped = 0
            for v in values:
                try:
                    conn.execute(f"""
                        INSERT INTO {self.TABLE_NAME} VALUES (?, 'active', 0)
                    """, (v,))
                    added += 1
                except sqlite3.IntegrityError:
                    skipped += 1
            conn.execute("COMMIT;")
        return added, skipped

    def update_item(self, old_value, new_value):
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            row = conn.execute(f"""
                SELECT status, last_used FROM {self.TABLE_NAME}
                WHERE {self.COLUMN_NAME}=?
            """, (old_value,)).fetchone()
            if not row:
                conn.execute("COMMIT;")
                raise ValueError(f"'{old_value}' not found")
            if old_value != new_value:
                existing = conn.execute(f"""
                    SELECT 1 FROM {self.TABLE_NAME}
                    WHERE {self.COLUMN_NAME}=?
                """, (new_value,)).fetchone()
                if existing:
                    conn.execute("COMMIT;")
                    raise ValueError(f"'{new_value}' already exists")
                conn.execute(f"DELETE FROM {self.TABLE_NAME} WHERE {self.COLUMN_NAME}=?", (old_value,))
                conn.execute(f"""
                    INSERT INTO {self.TABLE_NAME} VALUES (?, ?, ?)
                """, (new_value, row[0], row[1]))
            conn.execute("COMMIT;")

    def delete_item(self, value):
        with self._connect() as conn:
            conn.execute(f"DELETE FROM {self.TABLE_NAME} WHERE {self.COLUMN_NAME}=?", (value,))

    def delete_items(self, values):
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            for v in values:
                conn.execute(f"DELETE FROM {self.TABLE_NAME} WHERE {self.COLUMN_NAME}=?", (v,))
            conn.execute("COMMIT;")

    def delete_all(self):
        with self._connect() as conn:
            conn.execute(f"DELETE FROM {self.TABLE_NAME}")
            conn.execute("VACUUM;")

    def set_item_status(self, value, status):
        if status not in ("active", "inactive"):
            raise ValueError("status must be 'active' or 'inactive'")
        with self._connect() as conn:
            conn.execute(f"""
                UPDATE {self.TABLE_NAME} SET status=? WHERE {self.COLUMN_NAME}=?
            """, (status, value))

    def set_items_status(self, values, status):
        if status not in ("active", "inactive"):
            raise ValueError("status must be 'active' or 'inactive'")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            for v in values:
                conn.execute(f"""
                    UPDATE {self.TABLE_NAME} SET status=? WHERE {self.COLUMN_NAME}=?
                """, (status, v))
            conn.execute("COMMIT;")

    def get_stats(self):
        with self._connect() as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM {self.TABLE_NAME}").fetchone()[0]
            active = conn.execute(f"SELECT COUNT(*) FROM {self.TABLE_NAME} WHERE status='active'").fetchone()[0]
            inactive = conn.execute(f"SELECT COUNT(*) FROM {self.TABLE_NAME} WHERE status='inactive'").fetchone()[0]
            last = conn.execute(f"""
                SELECT {self.COLUMN_NAME}, last_used FROM {self.TABLE_NAME}
                ORDER BY last_used DESC LIMIT 1
            """).fetchone()
        return {
            "total": total,
            "active": active,
            "inactive": inactive,
            "last_used_value": last[0] if last else None,
            "last_used_time": last[1] if last else None,
        }


class ProxyRotator(BaseRotator):
    TABLE_NAME = "proxies"
    COLUMN_NAME = "proxy"


class AccountRotator(BaseRotator):
    TABLE_NAME = "accounts"
    COLUMN_NAME = "account"


app = FastAPI()

API_KEY = os.environ.get("ROTATOR_API_KEY", "!i54sH0dq4bRHLLwykI!YzWYfNiOLVIDC#Xu%78KVv^hLH*K^pafZ%8lfXbxvUBO@5H#51j2#$NvbHXHJ*o&uHVbTrq4ze6^vR&6")
api_key_header = APIKeyHeader(name="x-api-key", auto_error=False)

def verify_api_key(api_key: str = Security(api_key_header)):
    if api_key != API_KEY:
        raise HTTPException(403, "Invalid API key")


class RequestModel(BaseModel):
    required: list[str]
    rotator: int


RequestModel.model_rebuild()


proxy_rotators = {}
account_rotators = {}

def get_proxy_rotator(rid: int):
    if rid not in proxy_rotators:
        rot = ProxyRotator(f"proxies_{rid}.db")
        txt = Path(f"proxies_{rid}.txt")
        if txt.exists() and rot.get_stats()["total"] == 0:
            rot.load_from_txt(str(txt))
        proxy_rotators[rid] = rot
    return proxy_rotators[rid]

def get_account_rotator(rid: int):
    if rid not in account_rotators:
        rot = AccountRotator(f"accounts_{rid}.db")
        txt = Path(f"accounts_{rid}.txt")
        if txt.exists() and rot.get_stats()["total"] == 0:
            rot.load_from_txt(str(txt))
        account_rotators[rid] = rot
    return account_rotators[rid]


@app.post("/next", dependencies=[Depends(verify_api_key)])
def get_next(body: RequestModel):
    result = {}
    req = set(body.required)

    invalid = req - {"proxy", "account"}
    if invalid:
        raise HTTPException(400, f"Invalid types: {invalid}")

    try:
        if "proxy" in req:
            result["proxy"] = get_proxy_rotator(body.rotator).get_fresh()
        if "account" in req:
            result["account"] = get_account_rotator(body.rotator).get_fresh()
        return result
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except Exception as e:
        raise HTTPException(500, str(e))


BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"

def _resolve_item_type(item_type: str):
    if item_type == "proxy":
        return "proxies"
    elif item_type == "account":
        return "accounts"
    raise HTTPException(400, f"Invalid type: {item_type}. Must be 'proxy' or 'account'.")

def _get_rotator(item_type: str, rotator_id: int):
    tbl = _resolve_item_type(item_type)
    if tbl == "proxies":
        return get_proxy_rotator(rotator_id)
    return get_account_rotator(rotator_id)


@app.get("/admin/api/rotators")
def list_rotators(api_key: str = Security(api_key_header)):
    if api_key != API_KEY:
        raise HTTPException(403, "Invalid API key")
    ids = set()
    for f in os.listdir(BASE_DIR):
        if f.startswith("proxies_") and f.endswith(".db"):
            ids.add(int(f.split("_")[1].split(".")[0]))
        if f.startswith("accounts_") and f.endswith(".db"):
            ids.add(int(f.split("_")[1].split(".")[0]))
    return sorted(ids) or [1]


@app.get("/admin/api/{item_type}/list")
def list_items(
    item_type: str,
    rotator: int = Query(1),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    search: Optional[str] = Query(None),
    status: Optional[str] = Query("all"),
    api_key: str = Security(api_key_header),
):
    if api_key != API_KEY:
        raise HTTPException(403, "Invalid API key")
    rot = _get_rotator(item_type, rotator)
    offset = (page - 1) * page_size
    items, total = rot.list_items(offset, page_size, search, status)
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
    }


@app.post("/admin/api/{item_type}/add")
def add_item(
    item_type: str,
    body: dict,
    api_key: str = Security(api_key_header),
):
    if api_key != API_KEY:
        raise HTTPException(403, "Invalid API key")
    rotator_id = body.get("rotator", 1)
    value = body.get("value", "").strip()
    if not value:
        raise HTTPException(400, "Value is required")
    rot = _get_rotator(item_type, rotator_id)
    try:
        rot.add_item(value)
        return {"success": True, "value": value}
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.post("/admin/api/{item_type}/bulk-add")
def bulk_add_items(
    item_type: str,
    body: dict,
    api_key: str = Security(api_key_header),
):
    if api_key != API_KEY:
        raise HTTPException(403, "Invalid API key")
    rotator_id = body.get("rotator", 1)
    values = [v.strip() for v in body.get("values", []) if v.strip()]
    if not values:
        raise HTTPException(400, "At least one value is required")
    rot = _get_rotator(item_type, rotator_id)
    added, skipped = rot.add_items(values)
    return {"success": True, "added": added, "skipped": skipped}


@app.put("/admin/api/{item_type}/update")
def update_item(
    item_type: str,
    body: dict,
    api_key: str = Security(api_key_header),
):
    if api_key != API_KEY:
        raise HTTPException(403, "Invalid API key")
    rotator_id = body.get("rotator", 1)
    old_value = body.get("old_value", "").strip()
    new_value = body.get("new_value", "").strip()
    if not old_value or not new_value:
        raise HTTPException(400, "old_value and new_value are required")
    rot = _get_rotator(item_type, rotator_id)
    try:
        rot.update_item(old_value, new_value)
        return {"success": True}
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.delete("/admin/api/{item_type}/delete")
def delete_item(
    item_type: str,
    body: dict,
    api_key: str = Security(api_key_header),
):
    if api_key != API_KEY:
        raise HTTPException(403, "Invalid API key")
    rotator_id = body.get("rotator", 1)
    value = body.get("value", "").strip()
    if not value:
        raise HTTPException(400, "Value is required")
    rot = _get_rotator(item_type, rotator_id)
    rot.delete_item(value)
    return {"success": True}


@app.post("/admin/api/{item_type}/bulk-delete")
def bulk_delete_items(
    item_type: str,
    body: dict,
    api_key: str = Security(api_key_header),
):
    if api_key != API_KEY:
        raise HTTPException(403, "Invalid API key")
    rotator_id = body.get("rotator", 1)
    values = [v.strip() for v in body.get("values", []) if v.strip()]
    if not values:
        raise HTTPException(400, "At least one value is required")
    rot = _get_rotator(item_type, rotator_id)
    rot.delete_items(values)
    return {"success": True, "deleted": len(values)}


@app.post("/admin/api/{item_type}/delete-all")
def delete_all_items(
    item_type: str,
    body: dict,
    api_key: str = Security(api_key_header),
):
    if api_key != API_KEY:
        raise HTTPException(403, "Invalid API key")
    rotator_id = body.get("rotator", 1)
    rot = _get_rotator(item_type, rotator_id)
    before = rot.get_stats()["total"]
    rot.delete_all()
    return {"success": True, "deleted": before}


@app.post("/admin/api/{item_type}/bulk-status")
def bulk_set_status(
    item_type: str,
    body: dict,
    api_key: str = Security(api_key_header),
):
    if api_key != API_KEY:
        raise HTTPException(403, "Invalid API key")
    rotator_id = body.get("rotator", 1)
    values = [v.strip() for v in body.get("values", []) if v.strip()]
    status = body.get("status", "")
    if not values:
        raise HTTPException(400, "At least one value is required")
    if status not in ("active", "inactive"):
        raise HTTPException(400, "status must be 'active' or 'inactive'")
    rot = _get_rotator(item_type, rotator_id)
    rot.set_items_status(values, status)
    return {"success": True, "updated": len(values)}


@app.get("/admin/api/{item_type}/stats")
def get_type_stats(
    item_type: str,
    rotator: int = Query(1),
    api_key: str = Security(api_key_header),
):
    if api_key != API_KEY:
        raise HTTPException(403, "Invalid API key")
    rot = _get_rotator(item_type, rotator)
    return rot.get_stats()


@app.post("/admin/api/{item_type}/load")
def load_from_txt(
    item_type: str,
    body: dict,
    api_key: str = Security(api_key_header),
):
    if api_key != API_KEY:
        raise HTTPException(403, "Invalid API key")
    rotator_id = body.get("rotator", 1)
    rot = _get_rotator(item_type, rotator_id)
    txt_path = f"proxies_{rotator_id}.txt" if item_type == "proxy" else f"accounts_{rotator_id}.txt"
    full_path = BASE_DIR / txt_path
    if not full_path.exists():
        raise HTTPException(404, f"File not found: {txt_path}")
    try:
        rot.load_from_txt(str(full_path))
        stats = rot.get_stats()
        return {"success": True, "stats": stats}
    except Exception as e:
        raise HTTPException(500, str(e))


STATIC_DIR.mkdir(exist_ok=True)

@app.get("/admin")
async def admin_page(api_key: str = Security(api_key_header)):
    html_path = STATIC_DIR / "index.html"
    if not html_path.exists():
        raise HTTPException(404, "Admin page not found")
    return FileResponse(str(html_path))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
