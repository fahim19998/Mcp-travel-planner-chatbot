# app/api/routes.py
from fastapi import APIRouter, HTTPException, Query, BackgroundTasks
from fastapi.responses import StreamingResponse
import json
import uuid
import asyncio
from typing import AsyncGenerator, Optional
import time

from app.models.travel import (
    ChatRequest,
    ChatResponse,
    StreamChunk,
    HealthResponse,
    ServiceMetrics,
    ErrorResponse,
    ChatMessage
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
    "hvar_related_requests": 0,
    "start_time": time.time()
}

def cleanup_old_requests(max_age_seconds: float = 3600):
    """Remove requests from active_requests that are older than max_age_seconds."""
    current_time = time.time()
    to_remove = []
    for req_id, req_data in active_requests.items():
        if current_time - req_data["start_time"] > max_age_seconds:
            to_remove.append(req_id)
    for req_id in to_remove:
        del active_requests[req_id]

def is_hvar_related_query(query: str) -> bool:
    """Check if query is related to Hvar or HVAR Local Guide services"""
    hvar_keywords = ["hvar", "croatia", "croatian", "adriatic", "dalmatia", "island"]
    service_keywords = ["boat", "tour", "transfer", "guide", "wine", "accommodation", "restaurant", "blue cave", "pakleni"]
    
    query_lower = query.lower()
    return any(keyword in query_lower for keyword in hvar_keywords + service_keywords)

async def generate_streaming_response(
    user_query: str, 
    request_id: str,
    context_messages: Optional[list] = None,
    timeout: Optional[float] = None
) -> AsyncGenerator[str, None]:
    """Generate streaming response for HVAR Local Guide travel planning with timeout handling"""
    
    start_time = time.time()
    is_hvar_query = is_hvar_related_query(user_query)
    
    if is_hvar_query:
        request_metrics["hvar_related_requests"] += 1
    
    active_requests[request_id] = {
        "start_time": start_time,
        "query": user_query[:100] + "..." if len(user_query) > 100 else user_query,
        "status": "processing",
        "is_hvar_related": is_hvar_query
    }
    
    try:
        # Use custom timeout if provided, otherwise use settings default
        operation_timeout = timeout or settings.OVERALL_OPERATION_TIMEOUT
        
        chunk_index = 0
        context_used = bool(context_messages and len(context_messages) > 0)
        
        # Stream with timeout
        try:
            async with asyncio.timeout(operation_timeout):
                async for chunk in travel_service.get_itinerary_stream(
                    user_query, 
                    context_messages=context_messages
                ):
                    chunk_index += 1
                    elapsed_time = time.time() - start_time
                    
                    response_chunk = StreamChunk(
                        chunk=chunk,
                        is_complete=False,
                        request_id=request_id,
                        elapsed_time=elapsed_time,
                        chunk_index=chunk_index,
                        context_used=context_used
                    )
                    
                    yield f"data: {response_chunk.model_dump_json()}\n\n"
                    
        except asyncio.TimeoutError:
            logger.error(f"Streaming response timeout for request {request_id}")
            active_requests[request_id]["status"] = "timeout"
            request_metrics["timeout_requests"] += 1
            
            # Provide HVAR Local Guide branded timeout message
            timeout_message = """
🏝️ **HVAR Local Guide - We're Still Here!**

⚠️ The automated search took longer than expected, but don't worry! As your local experts on the beautiful island of Hvar, we're always ready to help you plan the perfect Croatian adventure.

📞 **Contact us directly for immediate assistance:**
📱 WhatsApp: +385 98 557 311
✉️ Email: info@hvarlocalguide.com
🌐 Website: https://hvarlocalguide.com

*Personal service is always faster than automated searches!* 
""" if is_hvar_query else f"Request timed out after {operation_timeout} seconds. Please try again with a simpler query."
            
            error_chunk = StreamChunk(
                chunk=timeout_message,
                is_complete=True,
                request_id=request_id,
                elapsed_time=time.time() - start_time,
                chunk_index=chunk_index,
                context_used=context_used,
                error=f"Request timed out after {operation_timeout} seconds",
                error_type="timeout",
                retry_suggested=True
            )
            yield f"data: {error_chunk.model_dump_json()}\n\n"
            return
            
        except Exception as e:
            logger.error(f"Error in streaming iteration: {str(e)}")
            active_requests[request_id]["status"] = "error"
            request_metrics["failed_requests"] += 1
            
            error_message = """
🏝️ **HVAR Local Guide - Technical Hiccup!**

Don't let a technical issue stop your Hvar adventure! Our experienced team is always ready to help.

📞 **Get personal assistance:**
📱 WhatsApp: +385 98 557 311
✉️ Email: info@hvarlocalguide.com

*Sometimes the best travel planning happens with a personal touch!*
""" if is_hvar_query else f"Streaming error: {str(e)}"
            
            error_chunk = StreamChunk(
                chunk=error_message,
                is_complete=True,
                request_id=request_id,
                elapsed_time=time.time() - start_time,
                chunk_index=chunk_index,
                context_used=context_used,
                error=str(e),
                error_type="streaming_error",
                retry_suggested=True
            )
            yield f"data: {error_chunk.model_dump_json()}\n\n"
            return
        
        # Send completion signal
        active_requests[request_id]["status"] = "completed"
        request_metrics["successful_requests"] += 1
        
        final_chunk = StreamChunk(
            chunk="",
            is_complete=True,
            request_id=request_id,
            elapsed_time=time.time() - start_time,
            chunk_index=chunk_index,
            context_used=context_used
        )
        yield f"data: {final_chunk.model_dump_json()}\n\n"
        
    except Exception as e:
        logger.error(f"Error in streaming response: {str(e)}")
        active_requests[request_id]["status"] = "error"
        request_metrics["failed_requests"] += 1
        
        error_type = "timeout" if "timeout" in str(e).lower() else "general"
        
        # Provide branded error message for HVAR queries
        if is_hvar_query:
            error_message = """
🏝️ **HVAR Local Guide - We're Here to Help!**

While our system encountered a brief issue, our team is always available for personalized assistance!

📞 **Contact us now:**
📱 WhatsApp: +385 98 557 311, +385 95 531 2248, +385 95 875 39772
✉️ Email: info@hvarlocalguide.com, mario@hvarlocalguide.com, anamaria@hvarlocalguide.com
🌐 Website: https://hvarlocalguide.com

*Your perfect Hvar experience is just a message away!*
"""
        else:
            error_message = str(e)
        
        error_chunk = StreamChunk(
            chunk=error_message,
            is_complete=True,
            request_id=request_id,
            elapsed_time=time.time() - start_time,
            chunk_index=0,
            context_used=False,
            error=str(e),
            error_type=error_type,
            retry_suggested=error_type == "timeout"
        )
        yield f"data: {error_chunk.model_dump_json()}\n\n"
    
    finally:
        # Clean up request tracking
        if request_id in active_requests:
            del active_requests[request_id]

@travel_router.post("/chat", response_model=ChatResponse)
async def hvar_local_guide_chat(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    stream: bool = Query(False, description="Enable streaming response"),
    timeout: Optional[float] = Query(None, description="Request timeout in seconds", ge=5.0, le=300.0)
):
    """
    HVAR Local Guide chat endpoint for travel planning with browser cache-based context
    
    - Virtual assistant for HVAR Local Guide tourist agency
    - Takes query and optional context messages from browser cache
    - No database or user ID required
    - Context is managed entirely on the client side
    - Integrated RAG system for HVAR Local Guide services
    """
    request_id = str(uuid.uuid4())
    request_metrics["total_requests"] += 1
    start_time = time.time()
    
    # Validate request
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    
    is_hvar_query = is_hvar_related_query(request.query)
    
    # Validate context messages if provided
    context_messages = None
    if request.context_messages:
        # Convert Pydantic models to dict for the service
        context_messages = [msg.model_dump() for msg in request.context_messages]
        
        # Limit context messages to prevent token overflow
        if len(context_messages) > settings.MAX_CONTEXT_MESSAGES:
            context_messages = context_messages[-settings.MAX_CONTEXT_MESSAGES:]
        
        logger.info(f"Using {len(context_messages)} context messages")
    
    logger.info(f"Received HVAR Local Guide chat request: {request.query[:100]}... (ID: {request_id}, Stream: {stream}, Hvar-related: {is_hvar_query})")
    
    # Add background cleanup task
    background_tasks.add_task(cleanup_old_requests)
    
    try:
        if stream:
            # Return streaming response
            return StreamingResponse(
                generate_streaming_response(
                    request.query, 
                    request_id,
                    context_messages=context_messages,
                    timeout=timeout
                ),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Headers": "Cache-Control",
                    "X-Request-ID": request_id,
                    "X-Service-Provider": "HVAR-Local-Guide"
                }
            )
        else:
            # Return complete response
            operation_timeout = timeout or settings.OVERALL_OPERATION_TIMEOUT
            
            try:
                content = await asyncio.wait_for(
                    travel_service.get_itinerary(
                        request.query,
                        context_messages=context_messages
                    ),
                    timeout=operation_timeout
                )
                
                processing_time = time.time() - start_time
                request_metrics["successful_requests"] += 1
                
                if is_hvar_query:
                    request_metrics["hvar_related_requests"] += 1
                
                context_used = bool(context_messages and len(context_messages) > 0)
                context_messages_count = len(context_messages) if context_messages else 0
                
                return ChatResponse(
                    status="success",
                    message="HVAR Local Guide response generated successfully",
                    content=content,
                    processing_time=processing_time,
                    context_used=context_used,
                    context_messages_count=context_messages_count
                )
                
            except asyncio.TimeoutError:
                logger.error(f"Request {request_id} timed out after {operation_timeout} seconds")
                request_metrics["timeout_requests"] += 1
                
                if is_hvar_query:
                    timeout_message = f"""# HVAR Local Guide - Personal Service Available

🏝️ **Don't worry - we're still here to help!**

⚠️ **Search Timeout:** Our automated search took longer than expected for your query: "{request.query}"

**Why this happened:**
- High demand on travel search services
- Complex search requirements
- Network connectivity issues

**Your solution - Personal Service:**
As local experts on the beautiful island of Hvar, we offer something better than automated searches - personalized recommendations!

**🌊 Our Services Include:**
- Boat excursions to Blue Cave, Pakleni Islands, Golden Horn
- Speedboat transfers Hvar ↔ Split Airport
- Guided tours with licensed guides
- Wine & gastronomy experiences
- Private apartments & boutique accommodation

**📞 Contact us now for immediate assistance:**
📱 WhatsApp: +385 98 557 311, +385 95 531 2248, +385 95 875 39772
✉️ Email: info@hvarlocalguide.com, mario@hvarlocalguide.com, anamaria@hvarlocalguide.com
🌐 Website: https://hvarlocalguide.com

💬 **Ready to explore Hvar?** Feel free to contact our team directly - we're happy to assist with personalized recommendations and instant booking!

*Sometimes the best travel planning happens with a personal touch from local experts!*"""
                else:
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

*Powered by HVAR Local Guide - Your Croatian travel experts*

We apologize for the inconvenience and appreciate your patience."""

                return ChatResponse(
                    status="timeout",
                    message=f"Request timed out after {operation_timeout} seconds",
                    content=timeout_message,
                    processing_time=time.time() - start_time,
                    context_used=False,
                    context_messages_count=0
                )
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in hvar_local_guide_chat: {str(e)}")
        request_metrics["failed_requests"] += 1
        
        # Return user-friendly error message with HVAR branding
        if "timeout" in str(e).lower():
            raise HTTPException(
                status_code=408, 
                detail="Request timeout. Please contact HVAR Local Guide directly for immediate assistance: +385 98 557 311"
            )
        else:
            raise HTTPException(
                status_code=500, 
                detail="Technical issue encountered. Contact HVAR Local Guide for personalized service: info@hvarlocalguide.com"
            )

@travel_router.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint for HVAR Local Guide travel service"""
    try:
        health_status = await travel_service.health_check()
        return HealthResponse(**health_status)
    except Exception as e:
        logger.error(f"Health check failed: {str(e)}")
        raise HTTPException(status_code=503, detail="Service health check failed")

@travel_router.get("/metrics", response_model=ServiceMetrics)
async def get_service_metrics():
    """Get service metrics and statistics"""
    uptime = time.time() - request_metrics["start_time"]
    
    return ServiceMetrics(
        total_requests=request_metrics["total_requests"],
        successful_requests=request_metrics["successful_requests"],
        failed_requests=request_metrics["failed_requests"],
        timeout_requests=request_metrics["timeout_requests"],
        uptime_seconds=uptime,
        active_requests=len(active_requests)
    )

@travel_router.get("/info")
async def service_info():
    """Get information about HVAR Local Guide service"""
    return {
        "service": "HVAR Local Guide Virtual Assistant",
        "description": "Professional tourist agency based on the island of Hvar, Croatia",
        "services": [
            "Boat excursions (Blue Cave, Pakleni Islands, Golden Horn)",
            "Speedboat transfers (Hvar ↔ Split Airport)",
            "Guided tours with licensed guides",
            "Wine & gastronomy experiences", 
            "Private apartments & boutique accommodation"
        ],
        "contact": {
            "website": "https://hvarlocalguide.com",
            "whatsapp": ["+385 98 557 311", "+385 95 531 2248", "+385 95 875 39772"],
            "emails": ["info@hvarlocalguide.com", "mario@hvarlocalguide.com", "anamaria@hvarlocalguide.com"]
        },
        "features": [
            "RAG-enhanced responses with local expertise",
            "Real-time travel search integration",
            "Context-aware conversations",
            "Streaming responses",
            "Personalized recommendations"
        ]
    }