"""Price Compare models — compare items, check logs, chart panels."""
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.base import Base


class CompareItem(Base):
    __tablename__ = "compare_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    item_name = Column(Text, nullable=False)
    vendor_name = Column(Text, nullable=True)
    source_type = Column(String(20), nullable=False)  # "website" or "google_sheet"
    is_active = Column(Boolean, default=True, nullable=False)
    last_price = Column(Text, nullable=True)
    last_checked_at = Column(DateTime, nullable=True)
    alert_status = Column(String(20), nullable=True)   # e.g. "item_missing"
    alert_detail = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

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

    check_logs = relationship("CompareCheckLog", back_populates="item", cascade="all, delete-orphan")
    panel_links = relationship("ChartPanelItem", back_populates="item", cascade="all, delete-orphan")


class CompareCheckLog(Base):
    __tablename__ = "compare_check_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    item_id = Column(Integer, ForeignKey("compare_items.id", ondelete="CASCADE"), nullable=False)
    status = Column(String(10), nullable=False)
    price_found = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    checked_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    item = relationship("CompareItem", back_populates="check_logs")


class ChartPanel(Base):
    __tablename__ = "chart_panels"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(Text, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    item_links = relationship("ChartPanelItem", back_populates="panel", cascade="all, delete-orphan")


class ChartPanelItem(Base):
    __tablename__ = "chart_panel_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    panel_id = Column(Integer, ForeignKey("chart_panels.id", ondelete="CASCADE"), nullable=False)
    item_id = Column(Integer, ForeignKey("compare_items.id", ondelete="CASCADE"), nullable=False)

    panel = relationship("ChartPanel", back_populates="item_links")
    item = relationship("CompareItem", back_populates="panel_links")
