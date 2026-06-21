# Proxy & Account Rotator

FastAPI-based service for rotating proxies and accounts with an admin panel.

## Setup

```bash
pip install fastapi uvicorn pydantic python-dotenv
```

## Usage

Create data files and start the server:

```bash
echo "account1@example.com" > accounts_1.txt
echo "proxy1.example.com:8080" > proxies_1.txt
python main.py
```

The server runs on `http://0.0.0.0:8000`.

### Rotation Endpoint

```bash
curl -X POST http://localhost:8000/next \
  -H "Content-Type: application/json" \
  -H "x-api-key: YOUR_API_KEY" \
  -d '{"required": ["proxy", "account"], "rotator": 1}'
```

### Admin Panel

Open `http://localhost:8000/admin` in your browser.

## Configuration

Set the API key via the `ROTATOR_API_KEY` environment variable or use the built-in default.

Data is stored in SQLite databases (`proxies_{id}.db`, `accounts_{id}.db`) and can be loaded from `.txt` files (`proxies_{id}.txt`, `accounts_{id}.txt`).

## License

MIT License — see [LICENSE.md](LICENSE.md).
