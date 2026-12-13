"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import List, Optional, Union
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
import json


class Settings(BaseSettings):
    """Core application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = Field(default="development", description="Application environment")
    APP_NAME: str = Field(default="Pebble", description="Application name")
    API_PREFIX: str = Field(default="/api/v1", description="Prefix for API routes")
    DEBUG: bool = Field(default=True, description="Debug mode")

    DATABASE_URL: str = Field(
        default="",
        description="NeonDB PostgreSQL connection string with psycopg 3 driver",
    )
    TEST_DATABASE_URL: Optional[str] = Field(
        default=None,
        description="NeonDB test branch connection string for integration testing",
    )

    SECRET_KEY: str = Field(
        default="dev-secret-key-change-in-production-min-32-chars",
        description="Secret key for security and token hashing",
    )
    JWT_SECRET: str = Field(
        default="dev-jwt-secret-key-change-in-production-min-32-chars",
        description="Secret key for JWT encoding and decoding",
    )
    JWT_ALGORITHM: str = Field(
        default="HS256",
        description="JWT encoding algorithm",
    )
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(
        default=60,
        description="Access token lifespan in minutes",
    )
    GOOGLE_CLIENT_ID: str = Field(
        default="",
        description="Google OAuth Client ID",
    )

    CORS_ORIGINS: Union[List[str], str] = Field(
        default=["http://localhost:5173"],
        description="Allowed CORS origins",
    )

    VIDEO_PROVIDER: str = Field(
        default="mock",
        description="Video generation provider (mock until Phase B11)",
    )
    VIDEO_ENGINE_URL: str = Field(
        default="http://localhost:8001",
        description="URL for teammate-owned video engine API",
    )
    VIDEO_ENGINE_API_KEY: str = Field(
        default="",
        description="X-API-Key header secret for video engine (optional)",
    )
    VIDEO_JOB_TIMEOUT_MINUTES: int = Field(
        default=30,
        description="Video generation job timeout in minutes",
    )
    PEBBLE_JOB_STALE_MINUTES: int = Field(
        default=20,
        description="Minutes after which an active video job is considered stale",
    )
    PROBLEM_FUZZY_AUTO_THRESHOLD: float = Field(
        default=0.75,
        description="Minimum pg_trgm similarity score to auto-resolve a problem",
    )
    PROBLEM_FUZZY_CLARIFY_THRESHOLD: float = Field(
        default=0.4,
        description="Minimum pg_trgm similarity score to ask for clarification",
    )

    INTENT_PROVIDER: str = Field(
        default="off",
        description="LLM intent classification provider ('off', 'mock', 'azure', 'groq', 'gemini')",
    )
    AZURE_OPENAI_ENDPOINT: str = Field(
        default="",
        description="Azure OpenAI endpoint URL",
    )
    AZURE_OPENAI_API_KEY: str = Field(
        default="",
        description="Azure OpenAI API key",
    )
    AZURE_OPENAI_DEPLOYMENT: str = Field(
        default="",
        description="Azure OpenAI deployment name",
    )
    AZURE_OPENAI_API_VERSION: str = Field(
        default="2024-02-15-preview",
        description="Azure OpenAI API version",
    )
    INTENT_TIMEOUT_SECONDS: float = Field(
        default=10.0,
        description="Timeout in seconds for intent classification requests",
    )
    GROQ_API_KEY: str = Field(
        default="",
        description="Groq API key",
    )
    GROQ_MODEL: str = Field(
        default="llama-3.1-8b-instant",
        description="Groq model name",
    )
    GEMINI_API_KEY: str = Field(
        default="",
        description="Google Gemini API key",
    )
    GEMINI_MODEL: str = Field(
        default="gemini-1.5-flash",
        description="Gemini model name",
    )

    # Code execution & compilation timeouts
    EXECUTION_TIMEOUT_SECONDS: int = Field(
        default=10,
        ge=1,
        le=30,
        description="Default timeout in seconds for user code execution",
    )
    JAVA_COMPILE_TIMEOUT_SECONDS: int = Field(
        default=30,
        ge=5,
        le=60,
        description="Timeout in seconds for javac compilation",
    )
    CPP_COMPILE_TIMEOUT_SECONDS: int = Field(
        default=25,
        ge=5,
        le=60,
        description="Timeout in seconds for g++ compilation",
    )

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, value: Union[str, List[str]]) -> List[str]:
        if isinstance(value, str):
            value = value.strip()
            if value.startswith("[") and value.endswith("]"):
                try:
                    return json.loads(value)
                except Exception:
                    pass
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
