from datetime import timedelta
from loguru import logger

from scheduler.celery_app import celery_app
from models.database import SessionLocal, Product, PriceHistory, ScrapeJob, PriceAlert
from models.database import MarketplaceEnum, ScrapeStatusEnum, utcnow_naive
from scrapers import get_scraper
from notifications.alerts import send_price_alert
from exports.excel_export import generate_daily_report


@celery_app.task(bind=True, max_retries=3, default_retry_delay=60)
def scrape_product(self, product_id: int):
    """Scrape a single product and save price history."""
    db = SessionLocal()
    job = ScrapeJob(
        marketplace=MarketplaceEnum.TOKOPEDIA,  # Will be updated
        status=ScrapeStatusEnum.RUNNING,
        started_at=utcnow_naive()
    )

    try:
        product = db.query(Product).filter(Product.id == product_id, Product.is_active == True).first()
        if not product:
            logger.warning(f"Product {product_id} not found or inactive")
            return

        job.marketplace = product.marketplace
        db.add(job)
        db.commit()

        scraper = get_scraper(product.marketplace.value)
        data = scraper.scrape(product.url)

        if not data.is_valid:
            job.status = ScrapeStatusEnum.FAILED
            job.error_log = data.error or "Invalid data returned"
            job.products_failed = 1
        else:
            # Save price history
            history = PriceHistory(
                product_id=product.id,
                price=data.price,
                original_price=data.original_price,
                discount_percentage=data.discount_percentage or 0,
                stock=data.stock,
                rating=data.rating,
                review_count=data.review_count,
                sold_count=data.sold_count,
                seller_name=data.seller_name,
                seller_location=data.seller_location,
                scraped_at=utcnow_naive()
            )
            db.add(history)

            # Update product metadata
            if data.name:
                product.name = data.name
            if data.image_url:
                product.image_url = data.image_url
            product.updated_at = utcnow_naive()
            db.commit()

            # Check alerts
            check_price_alerts.delay(product.id, data.price)

            job.status = ScrapeStatusEnum.SUCCESS
            job.products_scraped = 1
            logger.success(f"Saved price for {product.name[:50]}: {data.price}")

    except Exception as e:
        logger.error(f"Task error for product {product_id}: {e}")
        job.status = ScrapeStatusEnum.FAILED
        job.error_log = str(e)
        job.products_failed = 1
        db.commit()
        raise self.retry(exc=e)

    finally:
        job.finished_at = utcnow_naive()
        if job.started_at:
            job.duration_seconds = (job.finished_at - job.started_at).total_seconds()
        db.commit()
        db.close()


@celery_app.task
def scrape_all_active_products():
    """Trigger scraping for all active products."""
    db = SessionLocal()
    try:
        product_ids = [
            row[0]
            for row in db.query(Product.id)
            .filter(Product.is_active.is_(True))
            .all()
        ]
        logger.info(f"Queuing {len(product_ids)} products for scraping")

        for pid in product_ids:
            scrape_product.delay(pid)

        return {"queued": len(product_ids)}
    finally:
        db.close()


@celery_app.task
def check_price_alerts(product_id: int, current_price: float):
    """Check if any price alerts should be triggered."""
    db = SessionLocal()
    try:
        alerts = db.query(PriceAlert).filter(
            PriceAlert.product_id == product_id,
            PriceAlert.is_active.is_(True)
        ).all()
        if not alerts:
            return

        product = db.get(Product, product_id)
        # Previous price is the same for every alert on this product, so
        # fetch it once instead of once per percentage alert.
        previous = None
        if any(alert.alert_type == "price_drop_percent" for alert in alerts):
            previous = db.query(PriceHistory).filter(
                PriceHistory.product_id == product_id
            ).order_by(
                PriceHistory.scraped_at.desc(), PriceHistory.id.desc()
            ).offset(1).first()

        triggered = False
        for alert in alerts:
            if alert.threshold_value is None:
                continue
            should_trigger = False
            if alert.alert_type == "price_drop":
                should_trigger = current_price <= alert.threshold_value
            elif alert.alert_type == "price_drop_percent":
                if previous and previous.price and previous.price > 0:
                    drop_pct = ((previous.price - current_price) / previous.price) * 100
                    should_trigger = drop_pct >= alert.threshold_value

            if should_trigger:
                send_price_alert.delay(
                    product_name=product.name if product else f"Product #{product_id}",
                    marketplace=product.marketplace.value if product else "unknown",
                    current_price=current_price,
                    threshold=alert.threshold_value,
                    product_url=product.url if product else "",
                    alert_type=alert.alert_type
                )
                alert.last_triggered = utcnow_naive()
                triggered = True
        if triggered:
            db.commit()
    finally:
        db.close()


@celery_app.task
def send_daily_report():
    """Generate and send daily price report."""
    try:
        filepath = generate_daily_report()
        logger.info(f"Daily report generated: {filepath}")
        return {"report": filepath}
    except Exception as e:
        logger.error(f"Daily report error: {e}")


@celery_app.task
def cleanup_old_history(days: int = 90):
    """Remove price history older than N days."""
    db = SessionLocal()
    try:
        cutoff = utcnow_naive() - timedelta(days=max(1, days))
        deleted = db.query(PriceHistory).filter(
            PriceHistory.scraped_at < cutoff
        ).delete()
        db.commit()
        logger.info(f"Cleaned up {deleted} old price records")
        return {"deleted": deleted}
    finally:
        db.close()
