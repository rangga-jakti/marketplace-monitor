"""
Seed demo data into the database.
Run this after `alembic upgrade head` to have sample data for demos/screenshots.

Usage:
    python seed_data.py
"""
import random
from datetime import datetime, timedelta
from models.database import init_db, SessionLocal, Product, PriceHistory, ScrapeJob
from models.database import MarketplaceEnum, ScrapeStatusEnum

DEMO_PRODUCTS = [
    {
        "name": "ASUS ROG Zephyrus G14 AMD Ryzen 9 RTX 4060",
        "url": "https://www.tokopedia.com/asus-official/asus-rog-zephyrus-g14-2024",
        "marketplace": MarketplaceEnum.TOKOPEDIA,
        "brand": "ASUS",
        "image_url": "https://via.placeholder.com/200x200?text=ROG+G14",
        "base_price": 22_000_000,
    },
    {
        "name": "ASUS ROG Zephyrus G14 AMD Ryzen 9 RTX 4060",
        "url": "https://shopee.co.id/asus-official/rog-zephyrus-g14-2024",
        "marketplace": MarketplaceEnum.SHOPEE,
        "brand": "ASUS",
        "image_url": "https://via.placeholder.com/200x200?text=ROG+G14",
        "base_price": 21_500_000,
    },
    {
        "name": "Samsung Galaxy S24 Ultra 256GB Phantom Black",
        "url": "https://www.tokopedia.com/samsung-official/galaxy-s24-ultra",
        "marketplace": MarketplaceEnum.TOKOPEDIA,
        "brand": "Samsung",
        "image_url": "https://via.placeholder.com/200x200?text=S24+Ultra",
        "base_price": 19_999_000,
    },
    {
        "name": "Samsung Galaxy S24 Ultra 256GB Phantom Black",
        "url": "https://shopee.co.id/samsung-official/galaxy-s24-ultra",
        "marketplace": MarketplaceEnum.SHOPEE,
        "brand": "Samsung",
        "image_url": "https://via.placeholder.com/200x200?text=S24+Ultra",
        "base_price": 19_500_000,
    },
    {
        "name": "Sony WH-1000XM5 Wireless Noise Canceling Headphones",
        "url": "https://www.amazon.com/dp/B09XS7JWHH",
        "marketplace": MarketplaceEnum.AMAZON,
        "brand": "Sony",
        "image_url": "https://via.placeholder.com/200x200?text=WH-1000XM5",
        "base_price": 279.99,
    },
    {
        "name": "Logitech MX Master 3S Wireless Mouse",
        "url": "https://www.tokopedia.com/logitech-official/mx-master-3s",
        "marketplace": MarketplaceEnum.TOKOPEDIA,
        "brand": "Logitech",
        "image_url": "https://via.placeholder.com/200x200?text=MX+Master+3S",
        "base_price": 1_299_000,
    },
    {
        "name": "Logitech MX Master 3S Wireless Mouse",
        "url": "https://shopee.co.id/logitech-official/mx-master-3s",
        "marketplace": MarketplaceEnum.SHOPEE,
        "brand": "Logitech",
        "image_url": "https://via.placeholder.com/200x200?text=MX+Master+3S",
        "base_price": 1_250_000,
    },
    {
        "name": "Apple AirPods Pro 2nd Generation",
        "url": "https://www.amazon.com/dp/B0BDHWDR12",
        "marketplace": MarketplaceEnum.AMAZON,
        "brand": "Apple",
        "image_url": "https://via.placeholder.com/200x200?text=AirPods+Pro",
        "base_price": 189.99,
    },
]


def generate_price_history(base_price: float, days: int = 30) -> list[dict]:
    """Simulate realistic price fluctuations over time."""
    history = []
    price = base_price
    now = datetime.utcnow()

    for day in range(days, 0, -1):
        # Random fluctuation ±5%, occasional bigger drops (promo)
        promo = random.random() < 0.1  # 10% chance of promo day
        if promo:
            change = random.uniform(-0.15, -0.05)
        else:
            change = random.uniform(-0.03, 0.03)

        price = max(price * (1 + change), base_price * 0.7)
        original = base_price if price < base_price else None
        discount = round(((base_price - price) / base_price) * 100, 1) if price < base_price else 0

        history.append({
            "price": round(price, 2 if base_price < 10000 else 0),
            "original_price": round(original, 2 if base_price < 10000 else 0) if original else None,
            "discount_percentage": max(discount, 0),
            "stock": random.randint(10, 200),
            "rating": round(random.uniform(4.2, 5.0), 1),
            "review_count": random.randint(50, 5000),
            "sold_count": random.randint(100, 50000),
            "seller_name": "Official Store",
            "seller_location": random.choice(["Jakarta", "Surabaya", "Bandung", "Tangerang"]),
            "scraped_at": now - timedelta(days=day) + timedelta(hours=random.randint(0, 23)),
        })

    return history


def seed():
    print("🌱 Seeding demo data...")
    init_db()
    db = SessionLocal()

    try:
        for p_data in DEMO_PRODUCTS:
            # Skip if URL already exists
            existing = db.query(Product).filter(Product.url == p_data["url"]).first()
            if existing:
                print(f"  ⚠️  Skipping (exists): {p_data['name'][:50]}")
                continue

            product = Product(
                name=p_data["name"],
                url=p_data["url"],
                marketplace=p_data["marketplace"],
                brand=p_data["brand"],
                image_url=p_data["image_url"],
                is_active=True,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            db.add(product)
            db.flush()

            # Add 30 days of price history
            history_items = generate_price_history(p_data["base_price"])
            for h in history_items:
                db.add(PriceHistory(product_id=product.id, **h))

            print(f"  ✅ {p_data['marketplace'].value.title()}: {p_data['name'][:50]}")

        # Seed some scrape jobs
        for i in range(10):
            mkt = random.choice([MarketplaceEnum.TOKOPEDIA, MarketplaceEnum.SHOPEE, MarketplaceEnum.AMAZON])
            started = datetime.utcnow() - timedelta(hours=i * 2)
            duration = random.uniform(30, 180)
            db.add(ScrapeJob(
                marketplace=mkt,
                status=ScrapeStatusEnum.SUCCESS,
                products_scraped=random.randint(5, 20),
                products_failed=random.randint(0, 2),
                started_at=started,
                finished_at=started + timedelta(seconds=duration),
                duration_seconds=duration,
            ))

        db.commit()
        print(f"\n✅ Done! {len(DEMO_PRODUCTS)} products seeded with 30 days of price history.")
        print("   → Run `python dashboard/app.py` and open http://localhost:5000")

    except Exception as e:
        db.rollback()
        print(f"❌ Seed failed: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed()
