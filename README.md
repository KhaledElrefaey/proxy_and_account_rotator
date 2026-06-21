# Proxy & Account Rotator

FastAPI-based rotation service with a full-featured admin dashboard for managing proxies and accounts.

## Quick Start

```bash
pip install fastapi uvicorn pydantic python-dotenv

# Seed some data
echo -e "acc1@example.com\nacc2@example.com" > accounts_1.txt
echo -e "proxy1:8080\nproxy2:8080" > proxies_1.txt

python main.py
```

Open `http://localhost:8000/admin` and enter your API key.

---

## Admin Dashboard

The web-based admin panel (`/admin`) gives you full control over every rotator instance.

### Dashboard Tab

- **Stats cards** — total & active counts for proxies and accounts
- **Recent items** — last 5 proxies and 5 accounts with status and last-used timestamps
- **Rotator selector** — sidebar control to switch between multiple rotator instances (IDs)

### Proxies / Accounts Tabs (identical UI for both types)

| Feature | Description |
|--------|-------------|
| **Search** | Real-time search with debounce, filters across all values |
| **Status filter** | Show All / Active / Inactive only |
| **Add** | Add a single item via modal |
| **Bulk Add** | Paste multiple values (one per line) or upload a `.txt` file |
| **Import .txt** | Load items directly from `proxies_{id}.txt` / `accounts_{id}.txt` |
| **Delete All** | Wipe all items for the current rotator ID |

### Item Actions (per row)

| Action | Description |
|--------|-------------|
| **Click status badge** | Toggle between active / inactive |
| **Edit (pencil icon)** | Update the item value |
| **Delete (trash icon)** | Remove a single item |

### Bulk Operations

Select items via checkboxes, then:

- **Activate** — mark selected as active
- **Deactivate** — mark selected as inactive
- **Delete** — remove selected items
- **Clear** — deselect all

### Pagination

Items are paginated (50 per page) with page navigation controls.

---

## API Endpoints

### Rotation

```bash
curl -X POST http://localhost:8000/next \
  -H "Content-Type: application/json" \
  -H "x-api-key: YOUR_KEY" \
  -d '{"required": ["proxy", "account"], "rotator": 1}'
```

Returns the least-recently-used active item for each requested type.

### Admin CRUD

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/admin/api/rotators` | List all rotator IDs |
| `GET` | `/admin/api/{type}/list` | Paginated list with search & status filter |
| `POST` | `/admin/api/{type}/add` | Add a single item |
| `POST` | `/admin/api/{type}/bulk-add` | Bulk add items |
| `PUT` | `/admin/api/{type}/update` | Edit an item value |
| `DELETE` | `/admin/api/{type}/delete` | Delete an item |
| `POST` | `/admin/api/{type}/bulk-delete` | Bulk delete items |
| `POST` | `/admin/api/{type}/delete-all` | Delete all items (vacuum) |
| `POST` | `/admin/api/{type}/bulk-status` | Bulk set active/inactive |
| `GET` | `/admin/api/{type}/stats` | Total / active / inactive counts |
| `POST` | `/admin/api/{type}/load` | Import from `.txt` file |

Types: `proxy` or `account`.

---

## Data Storage

- SQLite databases: `proxies_{id}.db`, `accounts_{id}.db` (WAL mode)
- Text sources: `proxies_{id}.txt`, `accounts_{id}.txt` (auto-loaded on first request)
- Lines starting with `#` are treated as comments and ignored

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `ROTATOR_API_KEY` | (built-in) | API key for all endpoints |

## License

MIT — see [LICENSE.md](LICENSE.md).
