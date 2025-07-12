# app/api/routes.py
from fastapi import APIRouter, HTTPException, Query, BackgroundTasks
from fastapi.responses import StreamingResponse
import json
import uuid
import asyncio
from typing import AsyncGenerator, Optional
from datetime import datetime
import time
from pydantic import BaseModel, Field

from app.models.travel import (
    TravelRequest, 
    TravelResponse, 
    ErrorResponse,
    HealthResponse,
    ServiceMetrics,
    RequestStatus,
    CancellationResponse
)
from app.services.travel_service import travel_service
from app.core.config import settings
from app.core.logging import logger

travel_router = APIRouter()

# Request tracking for monitoring
active_requests = {}
request_metrics = {
    "total_requests": 0,
    "successful_requests": 0,
    "failed_requests": 0,
    "timeout_requests": 0,
    "start_time": time.time()
}

def cleanup_old_requests(max_age_seconds: float = 3600):
    """
    Remove requests from active_requests that are older than max_age_seconds.
    """
    current_time = time.time()
    to_remove = []
    for req_id, req_data in active_requests.items():
        if current_time - req_data["start_time"] > max_age_seconds:
            to_remove.append(req_id)
    for req_id in to_remove:
        del active_requests[req_id]

# Simple request model for backward compatibility
class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)

# Remove the duplicate import that was here

async def generate_streaming_response(
    user_query: str, 
    request_id: str, 
    timeout: Optional[float] = None
) -> AsyncGenerator[str, None]:
    """Generate streaming response for travel planning with timeout handling"""
    
    start_time = time.time()
    active_requests[request_id] = {
        "start_time": start_time,
        "query": user_query[:100] + "..." if len(user_query) > 100 else user_query,
        "status": "processing"
    }
    
    try:
        # Use custom timeout if provided, otherwise use settings default
        operation_timeout = timeout or settings.OVERALL_OPERATION_TIMEOUT
        
        chunk_index = 0
        
        # Create async generator with timeout
        async def _generate_with_timeout():
            nonlocal chunk_index
            try:
                async for chunk in travel_service.get_itinerary_stream(user_query):
                    chunk_index += 1
                    yield chunk
            except asyncio.TimeoutError:
                yield "⚠️ **Operation Timeout**: The travel search is taking longer than expected. Please try again with a simpler query or check back later."
                active_requests[request_id]["status"] = "timeout"
                request_metrics["timeout_requests"] += 1
            except Exception as e:
                yield f"❌ **Error**: {str(e)}"
                active_requests[request_id]["status"] = "error"
                request_metrics["failed_requests"] += 1
        
        # Stream with timeout
        try:
            async for chunk in asyncio.wait_for(_generate_with_timeout(), timeout=operation_timeout):
                elapsed_time = time.time() - start_time
                response_chunk = {
                    "chunk": chunk,
                    "is_complete": False,
                    "request_id": request_id,
                    "elapsed_time": elapsed_time,
                    "chunk_index": chunk_index
                }
                yield f"data: {json.dumps(response_chunk)}\n\n"
        except asyncio.TimeoutError:
            logger.error(f"Streaming response timeout for request {request_id}")
            active_requests[request_id]["status"] = "timeout"
            request_metrics["timeout_requests"] += 1
            
            error_chunk = {
                "error": f"Request timed out after {operation_timeout} seconds. Please try again with a simpler query.",
                "error_type": "timeout",
                "is_complete": True,
                "request_id": request_id,
                "elapsed_time": time.time() - start_time,
                "retry_suggested": True
            }
            yield f"data: {json.dumps(error_chunk)}\n\n"
            return
        
        # Send completion signal
        active_requests[request_id]["status"] = "completed"
        request_metrics["successful_requests"] += 1
        
        final_chunk = {
            "chunk": "",
            "is_complete": True,
            "request_id": request_id,
            "elapsed_time": time.time() - start_time,
            "chunk_index": chunk_index
        }
        yield f"data: {json.dumps(final_chunk)}\n\n"
        
    except Exception as e:
        logger.error(f"Error in streaming response: {str(e)}")
        active_requests[request_id]["status"] = "error"
        request_metrics["failed_requests"] += 1
        
        error_type = "timeout" if "timeout" in str(e).lower() else "general"
        error_chunk = {
            "error": str(e),
            "error_type": error_type,
            "is_complete": True,
            "request_id": request_id,
            "elapsed_time": time.time() - start_time,
            "retry_suggested": error_type == "timeout"
        }
        yield f"data: {json.dumps(error_chunk)}\n\n"
    
    finally:
        # Clean up request tracking
        if request_id in active_requests:
            del active_requests[request_id]


@travel_router.post("/chat", response_model=TravelResponse)
async def travel_chat(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    stream: bool = Query(False, description="Enable streaming response"),
    timeout: Optional[float] = Query(None, description="Request timeout in seconds", ge=5.0, le=300.0)
):
    """
    Enhanced chat endpoint for travel planning with timeout management
    """
    request_id = str(uuid.uuid4())
    request_metrics["total_requests"] += 1
    start_time = time.time()
    
    # Validate request
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    
    logger.info(f"Received travel chat request: {request.query[:100]}... (ID: {request_id}, Stream: {stream})")
    
    # Add background cleanup task
    background_tasks.add_task(cleanup_old_requests)
    
    try:
        if stream:
            # Return streaming response with timeout
            return StreamingResponse(
                generate_streaming_response(request.query, request_id, timeout),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Headers": "Cache-Control",
                    "X-Request-ID": request_id
                }
            )
        else:
            # Return complete response with timeout
            operation_timeout = timeout or settings.OVERALL_OPERATION_TIMEOUT
            
            try:
                itinerary = await asyncio.wait_for(
                    travel_service.get_itinerary(request.query),
                    timeout=operation_timeout
                )
                
                processing_time = time.time() - start_time
                request_metrics["successful_requests"] += 1
                
                return TravelResponse(
                    status="success",
                    message="Travel itinerary generated successfully",
                    itinerary=itinerary,
                    request_id=request_id,
                    processing_time=processing_time,
                    timeout_occurred=False
                )
                
            except asyncio.TimeoutError:
                logger.error(f"Request {request_id} timed out after {operation_timeout} seconds")
                request_metrics["timeout_requests"] += 1
                
                timeout_message = f"""# Request Timeout

⚠️ **Your travel search request timed out after {operation_timeout} seconds.**

**Query:** {request.query}

**What happened:** The travel search service is experiencing high demand or the request was too complex.

**Solutions:**
1. **Try again** - The service might be less busy now
2. **Simplify your query** - Be more specific about dates and destinations
3. **Break it down** - Search for flights and hotels separately
4. **Use shorter timeframes** - Search for shorter trips first

**Example of a simpler query:**
"Find flights and hotels for 2 adults in Paris for 3 days in September"

We apologize for the inconvenience and appreciate your patience."""

                return TravelResponse(
                    status="timeout",
                    message=f"Request timed out after {operation_timeout} seconds",
                    itinerary=timeout_message,
                    request_id=request_id,
                    processing_time=time.time() - start_time,
                    timeout_occurred=True
                )
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in travel_chat: {str(e)}")
        request_metrics["failed_requests"] += 1
        
        # Return user-friendly error message
        if "timeout" in str(e).lower():
            raise HTTPException(
                status_code=408, 
                detail="Request timeout. Please try again with a simpler query."
            )
        else:
            raise HTTPException(status_code=500, detail="Internal server error. Please try again.")


@travel_router.get("/health", response_model=HealthResponse)
async def health_check():
    """Enhanced health check endpoint with dependency status"""
    start_time = time.time()
    
    try:
        # Check service health with timeout
        health_data = await asyncio.wait_for(
            travel_service.health_check(),
            timeout=settings.HEALTH_CHECK_TIMEOUT
        )
        
        response_time = time.time() - start_time
        
        return HealthResponse(
            status="healthy",
            service="travel_planner",
            timestamp=datetime.utcnow(),
            response_time=response_time,
            details={
                **health_data,
                "active_requests": len(active_requests),
                "metrics": request_metrics,
                "timeout_config": settings.timeout_config,
                "environment": settings.ENVIRONMENT
            }
        )
        
    except asyncio.TimeoutError:
        return HealthResponse(
            status="unhealthy",
            service="travel_planner",
            timestamp=datetime.utcnow(),
            response_time=time.time() - start_time,
            details={
                "error": "Health check timed out",
                "active_requests": len(active_requests),
                "metrics": request_metrics,
                "timeout_duration": settings.HEALTH_CHECK_TIMEOUT
            }
        )
    except Exception as e:
        logger.error(f"Health check error: {str(e)}")
        return HealthResponse(
            status="unhealthy",
            service="travel_planner",
            timestamp=datetime.utcnow(),
            response_time=time.time() - start_time,
            details={
                "error": str(e),
                "active_requests": len(active_requests),
                "metrics": request_metrics
            }
        )


@travel_router.get("/metrics", response_model=ServiceMetrics)
async def get_metrics():
    """Get service metrics and active requests"""
    uptime = time.time() - request_metrics["start_time"]
    total_requests = request_metrics["total_requests"]
    
    return ServiceMetrics(
        total_requests=total_requests,
        successful_requests=request_metrics["successful_requests"],
        failed_requests=request_metrics["failed_requests"],
        timeout_requests=request_metrics["timeout_requests"],
        active_requests=len(active_requests),
        average_response_time=None,  # Could be calculated if we track response times
        uptime=uptime
    )


@travel_router.get("/status")
async def get_active_requests():
    """Get status of active requests"""
    current_time = time.time()
    
    active_request_details = []
    for req_id, req_data in active_requests.items():
        elapsed_time = current_time - req_data["start_time"]
        active_request_details.append(
            RequestStatus(
                request_id=req_id,
                status=req_data["status"],
                elapsed_time=elapsed_time,
                query_preview=req_data["query"]
            )
        )
    
    return {
        "active_requests": len(active_requests),
        "requests": active_request_details,
        "timeout_config": settings.timeout_config
    }


@travel_router.post("/cancel/{request_id}", response_model=CancellationResponse)
async def cancel_request(request_id: str):
    """Cancel an active request"""
    if request_id in active_requests:
        active_requests[request_id]["status"] = "cancelled"
        return CancellationResponse(
            request_id=request_id,
            message=f"Request {request_id} marked for cancellation",
            was_active=True
        )
    else:
        return CancellationResponse(
            request_id=request_id,
            message=f"Request {request_id} not found or already completed",
            was_active=False
        )


@travel_router.get("/")
async def travel_root():
    """Travel API root endpoint with enhanced documentation"""
    return {
        "message": "Travel Planner API - Enhanced with Timeout Management",
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "endpoints": {
            "POST /chat": "Chat endpoint for travel planning",
            "POST /chat?stream=true": "Streaming chat with real-time progress",
            "POST /chat?timeout=60": "Chat with custom timeout",
            "GET /health": "Health check with dependency status",
            "GET /metrics": "Service metrics and performance data",
            "GET /status": "Active requests status",
            "POST /cancel/{request_id}": "Cancel an active request",
            "GET /": "This documentation"
        },
        "features": {
            "timeout_management": "Configurable timeouts and retry logic",
            "streaming_responses": "Real-time updates for long-running requests",
            "request_tracking": "Monitor active requests and their status",
            "health_checks": "Detailed service health with dependency status",
            "metrics": "Comprehensive service metrics and performance data"
        },
        "documentation": "Visit the API documentation for more details"
    }