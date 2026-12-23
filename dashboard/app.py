import os
from datetime import timedelta

from flask import Flask, jsonify, render_template, request, send_file
from flask_cors import CORS
from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from config.settings import config
from models.database import (
    MarketplaceEnum,
    PriceHistory,
    Product,
    ScrapeJob,
    SessionLocal,
    utcnow_naive,
)
from scrapers import detect_marketplace, get_scraper

app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["SECRET_KEY"] = config.SECRET_KEY
CORS(app)

MAX_COMPARE_IDS = 20
MAX_DAYS = 365


def get_db():
    return SessionLocal()


def _error(message, status=400):
    return jsonify({"error": message}), status


def _iso(value):
    return value.isoformat() if value is not None else None


def _enum_value(value):
    return value.value if hasattr(value, "value") else value


def _parse_days(raw, default=30):
    """Return a valid day count, or None when the input is invalid."""
    if raw is None:
        return default
    try:
        days = int(raw)
    except (TypeError, ValueError):
        return None
    return days if 1 <= days <= MAX_DAYS else None


def _parse_marketplace(raw):
    """Return (MarketplaceEnum or None, error response or None)."""
    if raw is None or raw == "":
        return None, None
    try:
        return MarketplaceEnum(str(raw).strip().lower()), None
    except ValueError:
        choices = ", ".join(member.value for member in MarketplaceEnum)
        return None, _error(f"Unknown marketplace. Choose from: {choices}")


def _parse_pagination():
    """Return (limit, offset, error response). Both params are optional."""
    limit_raw = request.args.get("limit")
    offset_raw = request.args.get("offset", "0")
    try:
        limit = int(limit_raw) if limit_raw is not None else None
        offset = int(offset_raw)
    except ValueError:
        return None, None, _error("limit and offset must be integers")
    if limit is not None and not 1 <= limit <= 500:
        return None, None, _error("limit must be between 1 and 500")
    if offset < 0:
        return None, None, _error("offset must not be negative")
    return limit, offset, None


def _ranked_history():
    """PriceHistory rows ranked newest first within each product.

    Joining on rank 1 (or rank <= 2) replaces the old pattern of running
    one extra query per product to find its latest price.
    """
    ranked = select(
        PriceHistory,
        func.row_number()
        .over(
            partition_by=PriceHistory.product_id,
            order_by=(PriceHistory.scraped_at.desc(), PriceHistory.id.desc()),
        )
        .label("rn"),
    ).subquery()
    return ranked, aliased(PriceHistory, ranked)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/products", methods=["GET"])
def list_products():
    marketplace, error = _parse_marketplace(request.args.get("marketplace"))
    if error:
        return error
    limit, offset, error = _parse_pagination()
    if error:
        return error

    db = get_db()
    try:
        ranked, latest = _ranked_history()
        query = (
            db.query(Product, latest)
            .outerjoin(
                latest,
                and_(latest.product_id == Product.id, ranked.c.rn == 1),
            )
            .filter(Product.is_active.is_(True))
        )
        if marketplace is not None:
            query = query.filter(Product.marketplace == marketplace)
        query = query.order_by(Product.created_at.desc(), Product.id.desc())
        if limit is not None:
            query = query.limit(limit).offset(offset)
        elif offset:
            query = query.offset(offset)

        return jsonify(
            [
                {
                    "id": product.id,
                    "name": product.name,
                    "url": product.url,
                    "marketplace": _enum_value(product.marketplace),
                    "image_url": product.image_url,
                    "current_price": latest_row.price if latest_row else None,
                    "discount_percentage": (
                        latest_row.discount_percentage if latest_row else None
                    ),
                    "rating": latest_row.rating if latest_row else None,
                    "last_scraped": _iso(latest_row.scraped_at) if latest_row else None,
                }
                for product, latest_row in query.all()
            ]
        )
    finally:
        db.close()


@app.route("/api/products", methods=["POST"])
def add_product():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("JSON body is required")
    url = data.get("url")
    if not isinstance(url, str) or not url.strip():
        return _error("URL is required")
    url = url.strip()
    fallback_name = data.get("name", "Unknown Product")
    if not isinstance(fallback_name, str) or not fallback_name.strip():
        return _error("name must be a non-empty string")

    try:
        marketplace = detect_marketplace(url)
    except ValueError as exc:
        return _error(str(exc))

    db = get_db()
    try:
        existing = db.query(Product).filter(Product.url == url).first()
        if existing:
            return _error("Product URL already tracked", 409)

        try:
            product_data = get_scraper(marketplace).scrape(url)
        except Exception as exc:
            return _error(f"Scraping failed: {exc}", 502)

        product = Product(
            name=(product_data.name or fallback_name).strip(),
            url=url,
            marketplace=MarketplaceEnum(marketplace),
            product_id_external=product_data.product_id_external,
            image_url=product_data.image_url,
            brand=product_data.brand,
        )
        db.add(product)
        db.flush()

        if product_data.is_valid:
            db.add(
                PriceHistory(
                    product_id=product.id,
                    price=product_data.price,
                    original_price=product_data.original_price,
                    discount_percentage=product_data.discount_percentage or 0,
                    stock=product_data.stock,
                    rating=product_data.rating,
                    review_count=product_data.review_count,
                    sold_count=product_data.sold_count,
                    seller_name=product_data.seller_name,
                )
            )

        db.commit()
        return (
            jsonify(
                {
                    "id": product.id,
                    "name": product.name,
                    "marketplace": marketplace,
                }
            ),
            201,
        )
    except IntegrityError:
        db.rollback()
        return _error("Product URL already tracked", 409)
    finally:
        db.close()


@app.route("/api/products/<int:product_id>", methods=["DELETE"])
def delete_product(product_id: int):
    db = get_db()
    try:
        product = db.get(Product, product_id)
        if not product:
            return _error("Not found", 404)
        product.is_active = False
        db.commit()
        return jsonify({"message": "Product deactivated"})
    finally:
        db.close()


@app.route("/api/products/<int:product_id>/history")
def price_history(product_id: int):
    days = _parse_days(request.args.get("days"))
    if days is None:
        return _error(f"days must be an integer between 1 and {MAX_DAYS}")

    db = get_db()
    try:
        if db.get(Product, product_id) is None:
            return _error("Not found", 404)
        cutoff = utcnow_naive() - timedelta(days=days)
        history = (
            db.query(PriceHistory)
            .filter(
                PriceHistory.product_id == product_id,
                PriceHistory.scraped_at >= cutoff,
            )
            .order_by(PriceHistory.scraped_at.asc(), PriceHistory.id.asc())
            .all()
        )
        return jsonify(
            [
                {
                    "price": row.price,
                    "original_price": row.original_price,
                    "discount_percentage": row.discount_percentage,
                    "rating": row.rating,
                    "sold_count": row.sold_count,
                    "scraped_at": _iso(row.scraped_at),
                }
                for row in history
            ]
        )
    finally:
        db.close()


def _parse_compare_ids():
    """Accept ?ids=1,2,3 and ?ids=1&ids=2, deduplicated in request order."""
    product_ids = []
    seen = set()
    for raw in request.args.getlist("ids"):
        for part in str(raw).split(","):
            part = part.strip()
            if not part:
                continue
            try:
                product_id = int(part)
            except ValueError:
                return None, _error("ids must be integers")
            if product_id not in seen:
                seen.add(product_id)
                product_ids.append(product_id)
    if not product_ids:
        return None, _error("Provide product IDs")
    if len(product_ids) > MAX_COMPARE_IDS:
        return None, _error(f"Compare at most {MAX_COMPARE_IDS} products at once")
    return product_ids, None


@app.route("/api/compare")
def compare_products():
    product_ids, error = _parse_compare_ids()
    if error:
        return error

    db = get_db()
    try:
        ranked, latest = _ranked_history()
        rows = (
            db.query(Product, latest)
            .outerjoin(
                latest,
                and_(latest.product_id == Product.id, ranked.c.rn == 1),
            )
            .filter(Product.id.in_(product_ids))
            .all()
        )
        by_id = {product.id: (product, latest_row) for product, latest_row in rows}
        result = []
        for product_id in product_ids:
            if product_id not in by_id:
                continue
            product, latest_row = by_id[product_id]
            result.append(
                {
                    "id": product.id,
                    "name": product.name,
                    "marketplace": _enum_value(product.marketplace),
                    "price": latest_row.price if latest_row else None,
                    "rating": latest_row.rating if latest_row else None,
                    "sold_count": latest_row.sold_count if latest_row else None,
                    "url": product.url,
                    "image_url": product.image_url,
                }
            )
        return jsonify(result)
    finally:
        db.close()


@app.route("/api/stats")
def dashboard_stats():
    db = get_db()
    try:
        by_marketplace = (
            db.query(Product.marketplace, func.count(Product.id))
            .filter(Product.is_active.is_(True))
            .group_by(Product.marketplace)
            .all()
        )
        total_records = db.query(func.count(PriceHistory.id)).scalar() or 0
        recent_jobs = (
            db.query(ScrapeJob)
            .order_by(ScrapeJob.started_at.desc(), ScrapeJob.id.desc())
            .limit(5)
            .all()
        )

        # Two newest prices per active product in a single query.
        ranked, history = _ranked_history()
        rows = (
            db.query(Product, history)
            .join(history, history.product_id == Product.id)
            .filter(Product.is_active.is_(True), ranked.c.rn <= 2)
            .order_by(Product.id, ranked.c.rn)
            .all()
        )
        prices_by_product = {}
        for product, row in rows:
            prices_by_product.setdefault(product.id, (product, []))[1].append(row.price)

        biggest_drops = []
        for product, prices in prices_by_product.values():
            if len(prices) == 2 and prices[1] and prices[1] > 0:
                drop_pct = ((prices[1] - prices[0]) / prices[1]) * 100
                if drop_pct > 0:
                    biggest_drops.append(
                        {
                            "name": (product.name or "")[:60],
                            "marketplace": _enum_value(product.marketplace),
                            "old_price": prices[1],
                            "new_price": prices[0],
                            "drop_pct": round(drop_pct, 1),
                            "url": product.url,
                        }
                    )
        biggest_drops.sort(key=lambda item: item["drop_pct"], reverse=True)

        return jsonify(
            {
                "total_products": sum(count for _, count in by_marketplace),
                "total_records": total_records,
                "by_marketplace": {
                    _enum_value(marketplace): count
                    for marketplace, count in by_marketplace
                },
                "recent_jobs": [
                    {
                        "id": job.id,
                        "marketplace": _enum_value(job.marketplace),
                        "status": _enum_value(job.status),
                        "products_scraped": job.products_scraped,
                        "started_at": _iso(job.started_at),
                        "duration_seconds": job.duration_seconds,
                    }
                    for job in recent_jobs
                ],
                "biggest_drops": biggest_drops[:10],
            }
        )
    finally:
        db.close()


@app.route("/api/export/excel")
def export_excel():
    marketplace, error = _parse_marketplace(request.args.get("marketplace"))
    if error:
        return error
    days = _parse_days(request.args.get("days"))
    if days is None:
        return _error(f"days must be an integer between 1 and {MAX_DAYS}")

    # Imported here so the dashboard and its tests do not need pandas and
    # openpyxl unless an export is actually requested.
    from exports.excel_export import export_products_to_excel

    filepath = export_products_to_excel(
        marketplace=marketplace.value if marketplace else None,
        days=days,
    )
    if not filepath or not os.path.isfile(filepath):
        return _error("No data to export", 404)

    abs_path = os.path.abspath(filepath)
    return send_file(
        abs_path,
        as_attachment=True,
        download_name=os.path.basename(abs_path),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.route("/api/scrape/<int:product_id>", methods=["POST"])
def trigger_scrape(product_id: int):
    try:
        from scheduler.tasks import scrape_product

        task = scrape_product.delay(product_id)
        return jsonify({"task_id": task.id, "status": "queued"})
    except Exception as exc:
        return (
            jsonify(
                {
                    "status": "Redis not running",
                    "message": "Install Redis to enable live scraping",
                    "error": str(exc),
                }
            ),
            503,
        )


@app.route("/api/scrape/all", methods=["POST"])
def trigger_scrape_all():
    try:
        from scheduler.tasks import scrape_all_active_products

        task = scrape_all_active_products.delay()
        return jsonify({"task_id": task.id, "status": "queued"})
    except Exception as exc:
        return (
            jsonify(
                {
                    "status": "Redis not running",
                    "message": "Install Redis to enable live scraping",
                    "error": str(exc),
                }
            ),
            503,
        )


if __name__ == "__main__":
    from models.database import init_db

    init_db()
    app.run(debug=config.DEBUG, host="0.0.0.0", port=5000)
