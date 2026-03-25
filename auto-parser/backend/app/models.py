from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import JSON, DateTime, Float, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class PriceRow(Base):
    __tablename__ = "price_rows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    vendor_id: Mapped[str] = mapped_column(String(64), index=True)
    vendor_name: Mapped[str] = mapped_column(String(255))

    source_url: Mapped[str] = mapped_column(Text)
    sheet_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    gid: Mapped[str | None] = mapped_column(String(32), nullable=True)
    tab_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    tab_identifier: Mapped[str | None] = mapped_column(String(255), nullable=True)

    row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)

    raw_row: Mapped[dict[str, Any]] = mapped_column(JSON)

    product_name_raw: Mapped[str] = mapped_column(Text, default="")
    product_name_norm: Mapped[str] = mapped_column(Text, default="", index=True)

    option_raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    all_cells_norm: Mapped[str] = mapped_column(Text, default="", server_default="")

    price_raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    price_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(16), default="KRW")

    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=lambda: dt.datetime.now(dt.UTC))


Index("ix_price_rows_vendor_product", PriceRow.vendor_id, PriceRow.product_name_norm)


class RawGridRow(Base):
    __tablename__ = "raw_grid_rows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    vendor_id: Mapped[str] = mapped_column(String(64), index=True)
    vendor_name: Mapped[str] = mapped_column(String(255))

    source_url: Mapped[str] = mapped_column(Text)
    sheet_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    gid: Mapped[str | None] = mapped_column(String(32), nullable=True)
    tab_name: Mapped[str | None] = mapped_column(String(255), nullable=True)

    row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)

    raw_cells_json: Mapped[str] = mapped_column(Text, default="")
    all_cells_norm: Mapped[str] = mapped_column(Text, default="")

    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=lambda: dt.datetime.now(dt.UTC))


class VendorSync(Base):
    __tablename__ = "vendor_syncs"

    vendor_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    vendor_name: Mapped[str] = mapped_column(String(255))

    last_attempt_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)

