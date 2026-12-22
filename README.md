# 🛒 Marketplace Price Monitor

> Price tracking for Tokopedia, Shopee, and Amazon product pages, with a Flask dashboard, scheduled scraping, alerts, and Excel export.

![Python](https://img.shields.io/badge/Python-3.11-blue) ![Flask](https://img.shields.io/badge/Flask-3.0-lightgrey) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791) ![Redis](https://img.shields.io/badge/Redis-7-red) ![Docker](https://img.shields.io/badge/Docker-ready-2496ED) ![Playwright](https://img.shields.io/badge/Playwright-async-green)

## Features

| Feature | Details |
|---|---|
| **Multi-Marketplace** | Tokopedia, Shopee, Amazon with auto-detection |
| **Smart Scraping** | Playwright (JS sites) + BeautifulSoup (static) |
| **Request Hygiene** | User-Agent rotation, human-like delays, optional proxy list for the HTTP client |
| **Price History** | Full historical tracking with change detection |
| **Dashboard** | Web UI with price charts, auto-refresh every 30 seconds |
| **Scheduler** | Hourly automated scraping via Celery + Redis |
| **Price Alerts** | Telegram bot + Email notifications on price drops |
| **Excel Export** | Multi-sheet styled reports (history, summary, analysis) |
| **REST API** | JSON API for products, history, compare, stats, and export |
| **Docker** | One-command deployment with docker-compose |

## Tech Stack

```
Backend:    Python 3.11, Flask, SQLAlchemy
Scraping:   Playwright, Selenium, BeautifulSoup4, Requests
Database:   PostgreSQL 16
Queue:      Celery + Redis
Scheduler:  Celery Beat (cron-style)
Export:     openpyxl (Excel), pandas
Alerts:     Telegram Bot API, SMTP
Deploy:     Docker + docker-compose
```

## Quick Start

### Option 1: Docker (recommended)

```bash
git clone <repo>
cd marketplace-monitor

# Configure environment
cp .env.example .env
# Edit .env with your PostgreSQL, Redis, and Telegram credentials

# Start everything
docker compose up -d

# Dashboard → http://localhost:5000
```

### Option 2: Local Development

```bash
# Prerequisites: PostgreSQL + Redis running locally

python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium

cp .env.example .env              # Edit DATABASE_URL, REDIS_URL etc.

# Init database
python -c "from models.database import init_db; init_db()"

# Start Flask
python dashboard/app.py

# Start Celery worker (separate terminal)
celery -A scheduler.celery_app worker --loglevel=info

# Start scheduler beat (separate terminal)
celery -A scheduler.celery_app beat --loglevel=info
```

## Project Structure

```
marketplace-monitor/
├── scrapers/
│   ├── base.py           # BaseScraper with retry, anti-bot, proxy
│   ├── tokopedia.py      # Playwright + stealth (JS-rendered)
│   ├── shopee.py         # Playwright + API interception
│   ├── amazon.py         # Requests + BeautifulSoup
│   └── __init__.py       # Factory: get_scraper(), detect_marketplace()
├── models/
│   └── database.py       # SQLAlchemy models: Product, PriceHistory, ScrapeJob, Alert
├── scheduler/
│   ├── celery_app.py     # Celery init + beat schedule
│   └── tasks.py          # scrape_product, scrape_all, send_alert, cleanup
├── dashboard/
│   ├── app.py            # Flask routes + REST API
│   └── templates/
│       └── index.html    # Single-page dashboard UI
├── exports/
│   └── excel_export.py   # Multi-sheet Excel report
├── notifications/
│   └── alerts.py         # Telegram + Email alerts
├── config/
│   └── settings.py       # Centralized config from .env
├── docker-compose.yml    # app + worker + beat + postgres + redis
├── Dockerfile
└── requirements.txt
```

## API Reference

```http
GET  /api/products                    # List tracked products (?marketplace=&limit=&offset=)
POST /api/products                    # Add product (auto-detects marketplace)
     Body: {"url": "https://..."}
DELETE /api/products/:id              # Stop tracking

GET  /api/products/:id/history        # Price history (default: 30 days)
     ?days=30   (1 to 365)

GET  /api/compare?ids=1,2,3           # Compare products side-by-side
GET  /api/stats                       # Dashboard statistics
GET  /api/export/excel                # Download Excel report
     ?marketplace=tokopedia&days=30

POST /api/scrape/:id                  # Trigger manual scrape
POST /api/scrape/all                  # Scrape all active products
```

## Scraping Strategy

| Site | Method | Reason |
|---|---|---|
| Tokopedia | Playwright (async) | Heavy React SPA, needs browser |
| Shopee | Playwright + API intercept | Intercepts JSON API calls for cleaner data |
| Amazon | Requests + BeautifulSoup | Partially SSR, faster without browser |

## Scheduler

| Task | Schedule | Description |
|---|---|---|
| `scrape_all_active_products` | Every hour at :00 | Queues scrape for all active products |
| `send_daily_report` | 08:00 WIB | Generates the daily Excel report file |
| `cleanup_old_history` | 02:00 WIB | Purges history older than 90 days |

## Price Alert Setup

1. Create a Telegram bot via [@BotFather](https://t.me/botfather)
2. Get your Chat ID via [@userinfobot](https://t.me/userinfobot)
3. Add to `.env`:
   ```
   TELEGRAM_BOT_TOKEN=your_token
   TELEGRAM_CHAT_ID=your_chat_id
   PRICE_DROP_THRESHOLD=5.0    # Alert when price drops 5%+
   ```

## Environment Variables

| Variable | Description | Default |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection string | required |
| `REDIS_URL` | Redis connection string | `redis://localhost:6379/0` |
| `SCRAPE_INTERVAL_MINUTES` | How often to scrape | `60` |
| `PRICE_DROP_THRESHOLD` | % drop to trigger alert | `5.0` |
| `TELEGRAM_BOT_TOKEN` | Telegram bot token | optional |
| `PROXY_LIST` | Comma-separated proxy URLs | optional |

## Tests

The test suite uses in-memory SQLite and mocked scrapers, so it needs no
PostgreSQL, Redis, browser download, or network access:

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

105 tests pass locally on Python 3.12. GitHub Actions
(`.github/workflows/ci.yml`) runs the same suite on Python 3.11 and 3.12
plus a compile check over the whole codebase.

## Limitations

Scrapers depend on each marketplace's current page markup and API shape.
When a site changes its layout or blocks automated access, selectors may
need updating and scraping can fail; the API reports that as an error
instead of inventing data. Check each marketplace's terms before scraping
it, keep request rates modest, and only track pages you are allowed to
access. Prices are stored as naive UTC timestamps.

## License

MIT. See [LICENSE](LICENSE).
