from sqlalchemy import Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Seller(Base):
    __tablename__ = "sellers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    platform: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    website_url: Mapped[str] = mapped_column(String(512), nullable=False)

    prices = relationship("PriceHistory", back_populates="seller", cascade="all, delete-orphan")
    reviews = relationship("Review", back_populates="seller", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("name", "platform", name="uq_sellers_name_platform"),
    )
