from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class TrackedItem(Base):
    __tablename__ = "tracked_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    item_name = Column(Text, nullable=False)
    source_type = Column(String(20), nullable=False)  # "website" or "google_sheet"
    is_active = Column(Boolean, default=True, nullable=False)
    last_price = Column(Text, nullable=True)
    last_checked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    # Website fields
    url = Column(Text, nullable=True)
    login_id = Column(Text, nullable=True)
    login_pw = Column(Text, nullable=True)
    search_keyword = Column(Text, nullable=True)
    product_name = Column(Text, nullable=True)  # which product page to click into
    item_selector = Column(Text, nullable=True)  # which item row within the product

    # Google Sheet fields
    sheet_url = Column(Text, nullable=True)
    sheet_index = Column(Integer, nullable=True)  # 0-based tab index
    cell_range = Column(Text, nullable=True)  # e.g. "E434:F434"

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
    status = Column(String(10), nullable=False)  # "success" or "error"
    price_found = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    checked_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    item = relationship("TrackedItem", back_populates="check_logs")
