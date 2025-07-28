# app/main.py
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import uvicorn
from contextlib import asynccontextmanager
import logging

from app.api.routes import travel_router
from app.core.config import settings
from app.core.logging import setup_logging

# Setup logging
setup_logging()
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager"""
    # Startup
    logger.info(f"Starting {settings.PROJECT_NAME} v{settings.VERSION}")
    logger.info(f"Environment: {settings.ENVIRONMENT}")
    logger.info(f"CORS Origins: {settings.cors_origins}")
    logger.info("✅ No database required - using browser cache for chat memory")
    yield
    # Shutdown
    logger.info("Shutting down application")

# Create FastAPI app
app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="AI-powered travel planner using MCP agents with browser-based chat memory",
    lifespan=lifespan,
    docs_url="/docs" if (settings.DEBUG or settings.ENVIRONMENT == "development") else None,
    redoc_url="/redoc" if (settings.DEBUG or settings.ENVIRONMENT == "development") else None,
)

# Add CORS middleware with production-ready configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=[
        "Accept",
        "Accept-Language",
        "Content-Language",
        "Content-Type",
        "Authorization",
        "X-Requested-With",
        "X-CSRF-Token",
        "Origin",
        "User-Agent",
        "DNT",
        "Cache-Control",
        "X-Mx-ReqToken",
        "Keep-Alive",
        "X-Request-ID",
    ],
    expose_headers=["*"],
    max_age=86400,  # 24 hours
)

# Request logging middleware
@app.middleware("http")
async def log_requests(request: Request, call_next):
    # Only log in development or when debug is enabled
    if settings.ENVIRONMENT == "development" or settings.DEBUG:
        logger.info(f"Request: {request.method} {request.url}")
        if settings.DEBUG:
            logger.info(f"Headers: {dict(request.headers)}")
    
    response = await call_next(request)
    
    if settings.ENVIRONMENT == "development" or settings.DEBUG:
        logger.info(f"Response status: {response.status_code}")
    
    return response

# Include routers
app.include_router(travel_router, prefix="/api/v1/travel", tags=["travel"])

@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "Travel Planner API - Browser Cache Memory Edition",
        "version": settings.VERSION,
        "status": "healthy",
        "features": [
            "No database required",
            "Browser-based chat memory",
            "MCP agent integration",
            "Streaming responses"
        ],
        "endpoints": {
            "chat": "/api/v1/travel/chat",
            "health": "/api/v1/travel/health",
            "metrics": "/api/v1/travel/metrics"
        },
        "cors_origins": settings.cors_origins if settings.DEBUG else "configured"
    }

@app.get("/health")
async def health_check():
    """Simple health check endpoint"""
    return {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "memory_type": "browser_cache"
    }

@app.get("/api/v1/cors-test")
async def cors_test():
    """Test CORS configuration"""
    return {
        "message": "CORS test successful",
        "cors_origins": settings.cors_origins if settings.DEBUG else "configured",
        "environment": settings.ENVIRONMENT,
        "timestamp": "2025-01-28"
    }

# Fixed error handlers - return JSONResponse instead of dict
@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    return JSONResponse(
        status_code=404,
        content={
            "error": "Not Found",
            "message": "The requested endpoint does not exist",
            "available_endpoints": {
                "chat": "/api/v1/travel/chat",
                "health": "/api/v1/travel/health",
                "metrics": "/api/v1/travel/metrics",
                "docs": "/docs (if debug enabled)"
            }
        }
    )

@app.exception_handler(500)
async def internal_error_handler(request: Request, exc):
    logger.error(f"Internal server error: {str(exc)}")
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal Server Error",
            "message": "An unexpected error occurred",
            "support": "Check server logs for details"
        }
    )

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=settings.PORT,
        reload=settings.ENVIRONMENT == "development",
        log_level=settings.LOG_LEVEL.lower() if hasattr(settings, 'LOG_LEVEL') else "info"
    )