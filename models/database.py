from datetime import datetime
from sqlalchemy import (
    create_engine, Column, Integer, String, Float,
    DateTime, Boolean, ForeignKey, Text, Enum
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from sqlalchemy.pool import NullPool
import enum

from config.settings import config

Base = declarative_base()
engine = create_engine(config.DATABASE_URL, poolclass=NullPool)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class MarketplaceEnum(str, enum.Enum):
    TOKOPEDIA = "tokopedia"
    SHOPEE = "shopee"
    AMAZON = "amazon"


class ScrapeStatusEnum(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(500), nullable=False)
    url = Column(Text, nullable=False, unique=True)
    marketplace = Column(Enum(MarketplaceEnum), nullable=False)
    product_id_external = Column(String(200))  # ID from marketplace
    category = Column(String(200))
    brand = Column(String(200))
    image_url = Column(Text)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    price_history = relationship("PriceHistory", back_populates="product", cascade="all, delete-orphan")
    alerts = relationship("PriceAlert", back_populates="product", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Product {self.marketplace}:{self.name[:50]}>"


class PriceHistory(Base):
    __tablename__ = "price_history"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    price = Column(Float, nullable=False)
    original_price = Column(Float)          # Before discount
    discount_percentage = Column(Float, default=0)
    stock = Column(Integer)
    rating = Column(Float)
    review_count = Column(Integer)
    sold_count = Column(Integer)
    seller_name = Column(String(300))
    seller_location = Column(String(200))
    scraped_at = Column(DateTime, default=datetime.utcnow, index=True)

    product = relationship("Product", back_populates="price_history")


class ScrapeJob(Base):
    __tablename__ = "scrape_jobs"

    id = Column(Integer, primary_key=True, index=True)
    marketplace = Column(Enum(MarketplaceEnum), nullable=False)
    status = Column(Enum(ScrapeStatusEnum), default=ScrapeStatusEnum.PENDING)
    products_scraped = Column(Integer, default=0)
    products_failed = Column(Integer, default=0)
    error_log = Column(Text)
    started_at = Column(DateTime, default=datetime.utcnow)
    finished_at = Column(DateTime)
    duration_seconds = Column(Float)


class PriceAlert(Base):
    __tablename__ = "price_alerts"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    alert_type = Column(String(50))         # "price_drop", "back_in_stock", "price_above"
    threshold_value = Column(Float)         # price or percentage
    is_active = Column(Boolean, default=True)
    last_triggered = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)

    product = relationship("Product", back_populates="alerts")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    Base.metadata.create_all(bind=engine)
