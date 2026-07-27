from flask import Flask, jsonify, request, send_file, abort
from flask_cors import CORS
from datetime import datetime, timedelta
from sqlalchemy import func, desc
import os

from models.database import (
    SessionLocal, Product, PriceHistory, ScrapeJob, PriceAlert,
    MarketplaceEnum, ScrapeStatusEnum
)
from scrapers import get_scraper, detect_marketplace
from exports.excel_export import export_products_to_excel
from config.settings import config

app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["SECRET_KEY"] = config.SECRET_KEY
CORS(app)


def get_db():
    return SessionLocal()


# ─────────────────────────────────────────────
# Dashboard HTML
# ─────────────────────────────────────────────

@app.route("/")
def index():
    from flask import render_template
    return render_template("index.html")


# ─────────────────────────────────────────────
# Products API
# ─────────────────────────────────────────────

@app.route("/api/products", methods=["GET"])
def list_products():
    db = get_db()
    try:
        marketplace = request.args.get("marketplace")
        query = db.query(Product).filter(Product.is_active == True)
        if marketplace:
            query = query.filter(Product.marketplace == marketplace)

        products = query.order_by(Product.created_at.desc()).all()

        result = []
        for p in products:
            latest = db.query(PriceHistory)\
                .filter(PriceHistory.product_id == p.id)\
                .order_by(PriceHistory.scraped_at.desc())\
                .first()

            result.append({
                "id": p.id,
                "name": p.name,
                "url": p.url,
                "marketplace": p.marketplace.value,
                "image_url": p.image_url,
                "current_price": latest.price if latest else None,
                "discount_percentage": latest.discount_percentage if latest else None,
                "rating": latest.rating if latest else None,
                "last_scraped": latest.scraped_at.isoformat() if latest else None,
            })
        return jsonify(result)
    finally:
        db.close()


@app.route("/api/products", methods=["POST"])
def add_product():
    db = get_db()
    try:
        data = request.json
        url = data.get("url", "").strip()
        if not url:
            return jsonify({"error": "URL is required"}), 400

        try:
            marketplace = detect_marketplace(url)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        existing = db.query(Product).filter(Product.url == url).first()
        if existing:
            return jsonify({"error": "Product URL already tracked"}), 409

        scraper = get_scraper(marketplace)
        product_data = scraper.scrape(url)

        product = Product(
            name=product_data.name or data.get("name", "Unknown Product"),
            url=url,
            marketplace=marketplace,
            product_id_external=product_data.product_id_external,
            image_url=product_data.image_url,
            brand=product_data.brand,
        )
        db.add(product)
        db.flush()

        if product_data.is_valid:
            history = PriceHistory(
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
            db.add(history)

        db.commit()
        return jsonify({"id": product.id, "name": product.name, "marketplace": marketplace}), 201

    except Exception as e:
        db.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        db.close()


@app.route("/api/products/<int:product_id>", methods=["DELETE"])
def delete_product(product_id: int):
    db = get_db()
    try:
        product = db.query(Product).get(product_id)
        if not product:
            return jsonify({"error": "Not found"}), 404
        product.is_active = False
        db.commit()
        return jsonify({"message": "Product deactivated"})
    finally:
        db.close()


# ─────────────────────────────────────────────
# Price History API
# ─────────────────────────────────────────────

@app.route("/api/products/<int:product_id>/history")
def price_history(product_id: int):
    db = get_db()
    try:
        days = int(request.args.get("days", 30))
        cutoff = datetime.utcnow() - timedelta(days=days)

        history = db.query(PriceHistory)\
            .filter(
                PriceHistory.product_id == product_id,
                PriceHistory.scraped_at >= cutoff
            )\
            .order_by(PriceHistory.scraped_at.asc())\
            .all()

        return jsonify([{
            "price": h.price,
            "original_price": h.original_price,
            "discount_percentage": h.discount_percentage,
            "rating": h.rating,
            "sold_count": h.sold_count,
            "scraped_at": h.scraped_at.isoformat(),
        } for h in history])
    finally:
        db.close()


# ─────────────────────────────────────────────
# Compare API
# ─────────────────────────────────────────────

@app.route("/api/compare")
def compare_products():
    db = get_db()
    try:
        product_ids = [int(x) for x in request.args.getlist("ids")]
        if not product_ids:
            return jsonify({"error": "Provide product IDs"}), 400

        result = []
        for pid in product_ids:
            product = db.query(Product).get(pid)
            if not product:
                continue
            latest = db.query(PriceHistory)\
                .filter(PriceHistory.product_id == pid)\
                .order_by(PriceHistory.scraped_at.desc())\
                .first()

            result.append({
                "id": product.id,
                "name": product.name,
                "marketplace": product.marketplace.value,
                "price": latest.price if latest else None,
                "rating": latest.rating if latest else None,
                "sold_count": latest.sold_count if latest else None,
                "url": product.url,
                "image_url": product.image_url,
            })

        return jsonify(result)
    finally:
        db.close()


# ─────────────────────────────────────────────
# Stats / Dashboard API
# ─────────────────────────────────────────────

@app.route("/api/stats")
def dashboard_stats():
    db = get_db()
    try:
        total_products = db.query(Product).filter(Product.is_active == True).count()
        total_records = db.query(PriceHistory).count()

        by_marketplace = db.query(
            Product.marketplace, func.count(Product.id)
        ).filter(Product.is_active == True).group_by(Product.marketplace).all()

        recent_jobs = db.query(ScrapeJob)\
            .order_by(ScrapeJob.started_at.desc())\
            .limit(5).all()

        biggest_drops = []
        products = db.query(Product).filter(Product.is_active == True).limit(50).all()
        for p in products:
            prices = db.query(PriceHistory.price, PriceHistory.scraped_at)\
                .filter(PriceHistory.product_id == p.id)\
                .order_by(PriceHistory.scraped_at.desc())\
                .limit(2).all()

            if len(prices) == 2 and prices[1].price > 0:
                drop_pct = ((prices[1].price - prices[0].price) / prices[1].price) * 100
                if drop_pct > 0:
                    biggest_drops.append({
                        "name": p.name[:60],
                        "marketplace": p.marketplace.value,
                        "old_price": prices[1].price,
                        "new_price": prices[0].price,
                        "drop_pct": round(drop_pct, 1),
                        "url": p.url,
                    })

        biggest_drops.sort(key=lambda x: x["drop_pct"], reverse=True)

        return jsonify({
            "total_products": total_products,
            "total_records": total_records,
            "by_marketplace": {m.value: c for m, c in by_marketplace},
            "recent_jobs": [{
                "id": j.id,
                "marketplace": j.marketplace.value,
                "status": j.status.value,
                "products_scraped": j.products_scraped,
                "started_at": j.started_at.isoformat(),
                "duration_seconds": j.duration_seconds,
            } for j in recent_jobs],
            "biggest_drops": biggest_drops[:10],
        })
    finally:
        db.close()


# ─────────────────────────────────────────────
# Export API — FIXED: absolute path
# ─────────────────────────────────────────────

@app.route("/api/export/excel")
def export_excel():
    marketplace = request.args.get("marketplace")
    days = int(request.args.get("days", 30))

    filepath = export_products_to_excel(marketplace=marketplace, days=days)
    if not filepath:
        return jsonify({"error": "No data to export"}), 404

    abs_path = os.path.abspath(filepath)
    return send_file(
        abs_path,
        as_attachment=True,
        download_name=os.path.basename(abs_path),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# ─────────────────────────────────────────────
# Manual Scrape Trigger — FIXED: Redis error handling
# ─────────────────────────────────────────────

@app.route("/api/scrape/<int:product_id>", methods=["POST"])
def trigger_scrape(product_id: int):
    try:
        from scheduler.tasks import scrape_product
        task = scrape_product.delay(product_id)
        return jsonify({"task_id": task.id, "status": "queued"})
    except Exception as e:
        return jsonify({
            "status": "Redis not running",
            "message": "Install Redis to enable live scraping",
            "error": str(e)
        }), 503


@app.route("/api/scrape/all", methods=["POST"])
def trigger_scrape_all():
    try:
        from scheduler.tasks import scrape_all_active_products
        task = scrape_all_active_products.delay()
        return jsonify({"task_id": task.id, "status": "queued"})
    except Exception as e:
        return jsonify({
            "status": "Redis not running",
            "message": "Install Redis to enable live scraping",
            "error": str(e)
        }), 503


if __name__ == "__main__":
    from models.database import init_db
    init_db()
    app.run(debug=config.DEBUG, host="0.0.0.0", port=5000)