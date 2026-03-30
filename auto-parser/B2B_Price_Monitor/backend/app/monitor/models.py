"""Price Monitor models — tracked items, price history, check logs."""
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.base import Base


class TrackedItem(Base):
    __tablename__ = "tracked_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    item_name = Column(Text, nullable=False)
    source_type = Column(String(20), nullable=False)  # "website" or "google_sheet"
    is_active = Column(Boolean, default=True, nullable=False)
    last_price = Column(Text, nullable=True)
    last_checked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    vendor_name = Column(Text, nullable=True)
    alert_status = Column(String(20), nullable=True)  # null = normal, "item_missing", "fields_shifted"
    alert_detail = Column(Text, nullable=True)

    # Website fields
    url = Column(Text, nullable=True)
    login_id = Column(Text, nullable=True)
    login_pw = Column(Text, nullable=True)
    search_keyword = Column(Text, nullable=True)
    product_name = Column(Text, nullable=True)
    item_selector = Column(Text, nullable=True)

    # Google Sheet fields
    sheet_url = Column(Text, nullable=True)
    sheet_index = Column(Integer, nullable=True)
    cell_range = Column(Text, nullable=True)  # legacy
    sheet_fields = Column(Text, nullable=True)  # JSON: [{"name": ..., "cell": ...}, ...]
    sheet_expected_values = Column(Text, nullable=True)  # JSON: {"item_name": ..., "size": ...}

    price_history = relationship("PriceHistory", back_populates="item", cascade="all, delete-orphan")
    check_logs = relationship("CheckLog", back_populates="item", cascade="all, delete-orphan")


class PriceHistory(Base):
    __tablename__ = "price_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    item_id = Column(Integer, ForeignKey("tracked_items.id", ondelete="CASCADE"), nullable=False)
    old_price = Column(Text, nullable=True)
    new_price = Column(Text, nullable=False)
    changed_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    item = relationship("TrackedItem", back_populates="price_history")


class CheckLog(Base):
    __tablename__ = "check_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    item_id = Column(Integer, ForeignKey("tracked_items.id", ondelete="CASCADE"), nullable=False)
    status = Column(String(10), nullable=False)
    price_found = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    checked_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    item = relationship("TrackedItem", back_populates="check_logs")
