from datetime import datetime
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base


class SentimentAnalysisResult(Base):
    __tablename__ = "ml_sentiment_results"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    review_id = Column(Integer, ForeignKey("reviews.id", ondelete="CASCADE"), nullable=True)
    sentiment = Column(String(32), nullable=False)  # positive, negative, neutral
    confidence = Column(Float, nullable=False)
    model_name = Column(String(64), default="TF-IDF + LogisticRegression")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    product = relationship("Product")
    review = relationship("Review")


class ProductClusteringResult(Base):
    __tablename__ = "ml_clustering_results"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), unique=True, nullable=False)
    cluster_id = Column(Integer, nullable=False)
    cluster_label = Column(String(64), nullable=False)  # e.g. "Premium Flagship", "Budget Value"
    distance_to_center = Column(Float, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    product = relationship("Product")


class PriceAnomalyRecord(Base):
    __tablename__ = "ml_price_anomalies"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    observed_price = Column(Float, nullable=False)
    reference_price = Column(Float, nullable=False)
    absolute_gap = Column(Float, nullable=False)
    pct_gap = Column(Float, nullable=False)
    anomaly_score = Column(Float, nullable=False)
    method = Column(String(64), default="IsolationForest + IQR")
    anomaly_date = Column(DateTime, default=datetime.utcnow, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    product = relationship("Product")


class PriceForecastRecord(Base):
    __tablename__ = "ml_price_forecasts"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    forecast_date = Column(String(32), nullable=False)
    predicted_price = Column(Float, nullable=False)
    lower_bound = Column(Float, nullable=True)
    upper_bound = Column(Float, nullable=True)
    mae = Column(Float, nullable=True)
    rmse = Column(Float, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    product = relationship("Product")


class PriceRecommendationRecord(Base):
    __tablename__ = "ml_price_recommendations"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), unique=True, nullable=False)
    current_price = Column(Float, nullable=False)
    recommended_price = Column(Float, nullable=False)
    positioning = Column(String(64), nullable=False)
    explanation = Column(Text, nullable=False)
    confidence = Column(Float, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    product = relationship("Product")


class ModelTrainingRun(Base):
    __tablename__ = "ml_training_runs"

    id = Column(Integer, primary_key=True, index=True)
    model_type = Column(String(64), nullable=False)  # sentiment, clustering, anomaly, forecast
    status = Column(String(32), nullable=False)  # success, failed, insufficient_data
    metrics_json = Column(Text, nullable=True)
    trained_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    error_message = Column(Text, nullable=True)
