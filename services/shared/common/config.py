"""
Configuration management for all microservices.

Provides centralized configuration using Pydantic settings
with environment variable support for different deployment environments.
"""

from functools import lru_cache
from typing import Optional
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.
    
    Attributes:
        app_name: Name of the application
        debug: Debug mode flag
        database_url: PostgreSQL connection string
        test_database_url: PostgreSQL connection string for testing
        secret_key: Secret key for JWT and session management
        algorithm: JWT signing algorithm
        access_token_expire_minutes: Token expiration time in minutes
        redis_url: Redis connection URL for caching and token blacklist
    """
    
    # Application
    app_name: str = "Workflow Platform"
    debug: bool = False
    
    # Database
    database_url: str = "postgresql://postgres:postgres@localhost:5432/workflow_platform"
    test_database_url: str = "postgresql://postgres:postgres@localhost:5432/workflow_platform_test"
    
    # Security
    secret_key: str = "your-secret-key-change-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    
    # Service URLs (for inter-service communication)
    # DB Access Layer
    user_service_url: str = "http://user-db-access-service:8001"
    customer_service_url: str = "http://customer-db-access-service:8002"
    job_service_url: str = "http://job-db-access-service:8003"

    # Business Logic Layer
    auth_service_url: str = "http://auth-service:8005"
    user_bl_service_url: str = "http://user-bl-service:8004"
    job_bl_service_url: str = "http://job-bl-service:8006"
    customer_bl_service_url: str = "http://customer-bl-service:8007"
    
    # Redis
    redis_url: str = "redis://redis:6379/0"
    
    # Cache TTL defaults (seconds)
    cache_ttl_short: int = 30    # Frequently changing data
    cache_ttl_medium: int = 120  # Moderately stable data
    cache_ttl_long: int = 300    # Rarely changing data
    
    class Config:
        """Pydantic configuration for settings."""
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False


@lru_cache()
def get_settings() -> Settings:
    """
    Get cached settings instance.
    
    Returns:
        Settings: Application settings singleton
    """
    return Settings()


# Global settings instance
settings = get_settings()
