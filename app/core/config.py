# app/core/config.py
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from typing import List
import os

class Settings(BaseSettings):
    """Application settings"""
    
    # Use Pydantic v2 model configuration
    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=True,
        extra='ignore'  # This will ignore extra environment variables like MONGODB_URL
    )
    
    PROJECT_NAME: str = "Travel Planner API"
    VERSION: str = "1.0.0"
    
    # API Configuration
    API_V1_STR: str = "/api/v1"
    PORT: int = 8018
    
    # CORS - Fixed for production
    ALLOWED_ORIGINS: List[str] = Field(
        default=[
            "http://localhost:3000", 
            "http://localhost:8018",
            "https://hvarlocalguide.com",
            "https://www.hvarlocalguide.com",
            "https://bot.hvarlocalguide.com"
        ],
        description="List of allowed origins for CORS"
    )
    
    # Production CORS Origins (from environment variable)
    CORS_ORIGINS: str = Field(
        default="",
        description="Comma-separated list of CORS origins for production"
    )
    
    # External APIs
    OPENAI_API_KEY: str
    MCP_SERVER_URL: str = "https://agents-mcp-hackathon-travel-planner-mcp.hf.space/gradio_api/mcp/sse"
    
    # OpenAI Configuration
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = "gpt-4.1"
    OPENAI_TIMEOUT: float = 60.0
    
    # MCP Server Timeout Configuration
    MCP_TIMEOUT: float = 30.0
    MCP_MAX_RETRIES: int = 3
    MCP_RETRY_DELAY: float = 2.0
    
    # General Timeout Settings (in seconds)
    OVERALL_OPERATION_TIMEOUT: float = 120.0
    STREAM_CHUNK_TIMEOUT: float = 30.0
    HEALTH_CHECK_TIMEOUT: float = 5.0
    
    # Connection Pool Settings
    MAX_CONNECTIONS: int = 10
    MAX_KEEPALIVE_CONNECTIONS: int = 5
    
    # Request Management
    MAX_CONCURRENT_REQUESTS: int = 20
    REQUEST_CLEANUP_INTERVAL: float = 300.0  # 5 minutes
    
    # Chat Memory Settings (for browser cache)
    MAX_CONTEXT_MESSAGES: int = 20
    MAX_MESSAGE_LENGTH: int = 10000
    CONTEXT_TOKEN_LIMIT: int = 8000
    
    # Environment Configuration
    ENVIRONMENT: str = "development"
    
    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    
    # Debug Mode
    DEBUG: bool = False
    
    @property
    def cors_origins(self) -> List[str]:
        """Get CORS origins based on environment"""
        if self.ENVIRONMENT == "production":
            # In production, get origins from environment variable
            if self.CORS_ORIGINS:
                return [origin.strip() for origin in self.CORS_ORIGINS.split(",")]
            else:
                # Production fallback: use configured origins
                return self.ALLOWED_ORIGINS
        else:
            # Development/testing: use configured origins
            return self.ALLOWED_ORIGINS
    
    @property
    def timeout_config(self) -> dict:
        """Get timeout configuration based on environment"""
        base_config = {
            "mcp_timeout": self.MCP_TIMEOUT,
            "openai_timeout": self.OPENAI_TIMEOUT,
            "overall_timeout": self.OVERALL_OPERATION_TIMEOUT,
            "max_retries": self.MCP_MAX_RETRIES,
            "retry_delay": self.MCP_RETRY_DELAY,
            "health_check_timeout": self.HEALTH_CHECK_TIMEOUT
        }
        
        # Adjust timeouts based on environment
        if self.ENVIRONMENT == "production":
            base_config.update({
                "mcp_timeout": self.MCP_TIMEOUT * 1.5,
                "overall_timeout": self.OVERALL_OPERATION_TIMEOUT * 1.5,
                "max_retries": self.MCP_MAX_RETRIES + 2
            })
        elif self.ENVIRONMENT == "testing":
            base_config.update({
                "mcp_timeout": min(self.MCP_TIMEOUT * 0.5, 10.0),
                "overall_timeout": min(self.OVERALL_OPERATION_TIMEOUT * 0.5, 30.0),
                "max_retries": max(self.MCP_MAX_RETRIES - 1, 1)
            })
        
        return base_config

# Create settings instance
settings = Settings()