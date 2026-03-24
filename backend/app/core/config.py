"""
DocMind-X Configuration
Centralised settings loaded from environment variables.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    APP_ENV: Literal["development", "staging", "production"] = "development"
    APP_SECRET_KEY: str = "change-me-in-production"
    APP_DEBUG: bool = True
    CORS_ORIGINS: str = "http://localhost:3000"

    # Supabase
    SUPABASE_URL: str
    SUPABASE_ANON_KEY: str
    SUPABASE_SERVICE_KEY: str
    SUPABASE_STORAGE_BUCKET: str = "docmindx-documents"
    DATABASE_URL: str  # asyncpg://

    # Upstash Redis
    UPSTASH_REDIS_REST_URL: str = ""
    UPSTASH_REDIS_REST_TOKEN: str = ""
    REDIS_URL: str = ""

    # Qdrant
    QDRANT_URL: str = ""
    QDRANT_API_KEY: str = ""
    QDRANT_COLLECTION_DOCUMENTS: str = "docmindx_chunks"
    QDRANT_COLLECTION_TABLES: str = "docmindx_tables"

    # LLM
    LLM_PROVIDER: Literal["openai", "anthropic"] = "openai"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-sonnet-20241022"

    # ML
    ML_DEVICE: str = "cpu"
    ML_MODELS_DIR: str = "./ml/models"
    OCR_ENGINE: Literal["paddleocr", "doctr"] = "paddleocr"
    OCR_LANGUAGES: str = "en"
    LAYOUTLM_MODEL: str = "microsoft/layoutlmv3-base"
    DONUT_MODEL: str = "naver-clova-ix/donut-base"
    TABLE_TRANSFORMER_MODEL: str = "microsoft/table-transformer-detection"
    SENTENCE_TRANSFORMER_MODEL: str = "sentence-transformers/all-mpnet-base-v2"
    TAPAS_MODEL: str = "google/tapas-large-finetuned-wtq"

    # File Processing
    MAX_UPLOAD_SIZE_MB: int = 50
    ALLOWED_EXTENSIONS: str = "pdf,png,jpg,jpeg,tiff,bmp,csv,xlsx"
    MAX_PAGES_PER_DOC: int = 100
    PROCESSING_TIMEOUT_SECONDS: int = 300

    # Feature Flags
    ENABLE_DONUT_PIPELINE: bool = False
    ENABLE_ACTIVE_LEARNING: bool = True
    ENABLE_ANOMALY_AUTOENCODER: bool = True
    ENABLE_CROSS_DOC_GRAPH: bool = True

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",")]

    @property
    def allowed_extensions_list(self) -> list[str]:
        return [e.strip().lower() for e in self.ALLOWED_EXTENSIONS.split(",")]

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
