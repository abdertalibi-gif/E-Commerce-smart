from datetime import datetime, timezone
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class PriceHistory(Base):
    __tablename__ = "prices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seller_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("sellers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="MAD")
    availability: Mapped[str] = mapped_column(String(32), nullable=False, default="in_stock")
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="manual", index=True)
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="verified")
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

    product = relationship("Product", back_populates="prices")
    seller = relationship("Seller", back_populates="prices")

    __table_args__ = (
        CheckConstraint("price >= 0", name="ck_prices_non_negative"),
        Index("ix_prices_product_seller_date", "product_id", "seller_id", "collected_at"),
    )
