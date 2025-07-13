# app/api/routes.py
from fastapi import APIRouter, HTTPException, Query, BackgroundTasks, Path
from fastapi.responses import StreamingResponse
import json
import uuid
import asyncio
from typing import AsyncGenerator, Optional, List
from datetime import datetime
import time
from pydantic import BaseModel, Field

from app.models.travel import (
    HealthResponse,
    ServiceMetrics,
    ChatHistoryResponse,
    ChatMemoryStatsResponse,
    UpdateSessionTitleRequest,
    UserIdResponse,
    SimpleChatRequest,
    SimpleChatResponse
)
from app.services.travel_service import travel_service
from app.services.chat_memory_service import chat_memory_service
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
    """Remove requests from active_requests that are older than max_age_seconds."""
    current_time = time.time()
    to_remove = []
    for req_id, req_data in active_requests.items():
        if current_time - req_data["start_time"] > max_age_seconds:
            to_remove.append(req_id)
    for req_id in to_remove:
        del active_requests[req_id]

async def generate_streaming_response(
    user_query: str, 
    request_id: str, 
    session_id: Optional[str] = None,
    user_id: Optional[str] = None,
    use_memory: bool = True,
    max_context_messages: int = 10,
    timeout: Optional[float] = None
) -> AsyncGenerator[str, None]:
    """Generate streaming response for travel planning with timeout handling and memory"""
    
    start_time = time.time()
    active_requests[request_id] = {
        "start_time": start_time,
        "query": user_query[:100] + "..." if len(user_query) > 100 else user_query,
        "session_id": session_id,
        "status": "processing"
    }
    
    try:
        # Use custom timeout if provided, otherwise use settings default
        operation_timeout = timeout or settings.OVERALL_OPERATION_TIMEOUT
        
        chunk_index = 0
        context_used = False
        
        # Stream with timeout using asyncio.timeout (Python 3.11+)
        try:
            async with asyncio.timeout(operation_timeout):
                async for chunk in travel_service.get_itinerary_stream(
                    user_query, 
                    session_id=session_id,
                    user_id=user_id,
                    use_memory=use_memory,
                    max_context_messages=max_context_messages
                ):
                    chunk_index += 1
                    elapsed_time = time.time() - start_time
                    response_chunk = {
                        "chunk": chunk,
                        "is_complete": False,
                        "request_id": request_id,
                        "session_id": session_id,
                        "elapsed_time": elapsed_time,
                        "chunk_index": chunk_index,
                        "context_used": context_used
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
                "session_id": session_id,
                "elapsed_time": time.time() - start_time,
                "retry_suggested": True
            }
            yield f"data: {json.dumps(error_chunk)}\n\n"
            return
        except Exception as e:
            logger.error(f"Error in streaming iteration: {str(e)}")
            active_requests[request_id]["status"] = "error"
            request_metrics["failed_requests"] += 1
            
            error_chunk = {
                "error": f"Streaming error: {str(e)}",
                "error_type": "streaming_error",
                "is_complete": True,
                "request_id": request_id,
                "session_id": session_id,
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
            "session_id": session_id,
            "elapsed_time": time.time() - start_time,
            "chunk_index": chunk_index,
            "context_used": context_used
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
            "session_id": session_id,
            "elapsed_time": time.time() - start_time,
            "retry_suggested": error_type == "timeout"
        }
        yield f"data: {json.dumps(error_chunk)}\n\n"
    
    finally:
        # Clean up request tracking
        if request_id in active_requests:
            del active_requests[request_id]


# Route to generate random user ID
@travel_router.post("/generate-user-id", response_model=UserIdResponse)
async def generate_user_id():
    """Generate a random user ID for chat sessions"""
    try:
        # Generate a unique user ID with timestamp for better uniqueness
        timestamp = int(time.time() * 1000)  # Milliseconds
        random_part = str(uuid.uuid4()).replace('-', '')[:8]  # Short random string
        user_id = f"user_{timestamp}_{random_part}"
        
        logger.info(f"Generated new user ID: {user_id}")
        
        return UserIdResponse(
            user_id=user_id,
            expires_info="This user ID will be valid for 30 days of inactivity"
        )
        
    except Exception as e:
        logger.error(f"Error generating user ID: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to generate user ID")


# Simplified chat route that maintains history by user_id
@travel_router.post("/chat", response_model=SimpleChatResponse)
async def travel_chat(
    request: SimpleChatRequest,
    background_tasks: BackgroundTasks,
    stream: bool = Query(False, description="Enable streaming response"),
    timeout: Optional[float] = Query(None, description="Request timeout in seconds", ge=5.0, le=300.0)
):
    """
    Simplified chat endpoint for travel planning with automatic session management
    
    This endpoint automatically manages chat sessions per user_id:
    - Creates a new session for first-time users
    - Continues existing session for returning users
    - Maintains full chat history per user
    """
    request_id = str(uuid.uuid4())
    request_metrics["total_requests"] += 1
    start_time = time.time()
    
    # Validate request
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    
    if not request.user_id.strip():
        raise HTTPException(status_code=400, detail="User ID cannot be empty")
    
    logger.info(f"Received travel chat request from user {request.user_id}: {request.query[:100]}... (ID: {request_id}, Stream: {stream})")
    
    # Find or create session for this user
    session_id = None
    context_used = False
    
    try:
        # Get user's most recent active session
        user_sessions = await chat_memory_service.get_user_sessions(
            user_id=request.user_id,
            limit=1,
            offset=0
        )
        
        if user_sessions:
            # Use the most recent session
            session_id = user_sessions[0]["session_id"]
            logger.info(f"Using existing session {session_id} for user {request.user_id}")
        else:
            # Create new session for this user
            session_id = await chat_memory_service.create_session(
                user_id=request.user_id,
                title=f"Travel Chat - {request.query[:50]}..."
            )
            logger.info(f"Created new session {session_id} for user {request.user_id}")
            
    except Exception as e:
        logger.error(f"Error managing session for user {request.user_id}: {str(e)}")
        # Create a fallback session if needed
        try:
            session_id = await chat_memory_service.create_session(
                user_id=request.user_id,
                title=f"Travel Chat - {request.query[:50]}..."
            )
            logger.info(f"Created fallback session {session_id} for user {request.user_id}")
        except Exception as fallback_error:
            logger.error(f"Failed to create fallback session: {str(fallback_error)}")
            # Continue without memory if all session management fails
            session_id = f"temp_{request.user_id}_{int(time.time())}"
    
    # Add background cleanup task
    background_tasks.add_task(cleanup_old_requests)
    
    try:
        if stream:
            # Return streaming response
            return StreamingResponse(
                generate_streaming_response(
                    request.query, 
                    request_id,
                    session_id=session_id,
                    user_id=request.user_id,
                    use_memory=True,
                    max_context_messages=10,
                    timeout=timeout
                ),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Headers": "Cache-Control",
                    "X-Request-ID": request_id,
                    "X-Session-ID": session_id,
                    "X-User-ID": request.user_id
                }
            )
        else:
            # Return complete response with memory
            operation_timeout = timeout or settings.OVERALL_OPERATION_TIMEOUT
            
            try:
                content, final_session_id, context_used = await asyncio.wait_for(
                    travel_service.get_itinerary(
                        request.query,
                        session_id=session_id,
                        user_id=request.user_id,
                        use_memory=True,
                        max_context_messages=10
                    ),
                    timeout=operation_timeout
                )
                
                processing_time = time.time() - start_time
                request_metrics["successful_requests"] += 1
                
                # Get context information
                context_messages_count = 0
                if context_used:
                    try:
                        context_info = await chat_memory_service.get_session_context(
                            session_id=final_session_id or session_id,
                            max_tokens=8000
                        )
                        context_messages_count = len(context_info.get("messages", []))
                    except Exception as e:
                        logger.error(f"Error getting context info: {str(e)}")
                
                return SimpleChatResponse(
                    status="success",
                    message="Travel response generated successfully",
                    content=content,
                    session_id=final_session_id or session_id,
                    processing_time=processing_time,
                    context_used=context_used,
                    context_messages_count=context_messages_count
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

                return SimpleChatResponse(
                    status="timeout",
                    message=f"Request timed out after {operation_timeout} seconds",
                    content=timeout_message,
                    session_id=session_id,
                    processing_time=time.time() - start_time,
                    context_used=False,
                    context_messages_count=0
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


# Get user's chat history
@travel_router.get("/chat/history/{user_id}", response_model=List[ChatHistoryResponse])
async def get_user_chat_history(
    user_id: str = Path(..., description="User identifier"),
    limit: int = Query(10, description="Number of sessions to retrieve", ge=1, le=50),
    offset: int = Query(0, description="Offset for pagination", ge=0)
):
    """Get chat history for a specific user"""
    try:
        # Get user sessions
        sessions = await chat_memory_service.get_user_sessions(
            user_id=user_id,
            limit=limit,
            offset=offset
        )
        
        history = []
        for session in sessions:
            # Get messages for each session
            try:
                messages = await chat_memory_service.get_session_messages(
                    session_id=session["session_id"],
                    limit=50  # Last 50 messages per session
                )
                
                history.append(ChatHistoryResponse(
                    session_id=session["session_id"],
                    messages=messages,
                    total_messages=session.get("total_messages", len(messages)),
                    estimated_tokens=sum(len(msg.get("content", "")) // 4 for msg in messages),
                    has_more=session.get("total_messages", 0) > len(messages)
                ))
                
            except Exception as e:
                logger.error(f"Error getting messages for session {session['session_id']}: {str(e)}")
                continue
        
        logger.info(f"Retrieved {len(history)} chat sessions for user {user_id}")
        return history
        
    except Exception as e:
        logger.error(f"Error getting chat history for user {user_id}: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to retrieve chat history")


# Get specific session messages
@travel_router.get("/chat/session/{session_id}/messages")
async def get_session_messages(
    session_id: str = Path(..., description="Session identifier"),
    limit: int = Query(50, description="Number of messages to retrieve", ge=1, le=100),
    offset: int = Query(0, description="Offset for pagination", ge=0)
):
    """Get messages from a specific chat session"""
    try:
        messages = await chat_memory_service.get_session_messages(
            session_id=session_id,
            limit=limit,
            offset=offset
        )
        
        return {
            "session_id": session_id,
            "messages": messages,
            "count": len(messages),
            "limit": limit,
            "offset": offset
        }
        
    except Exception as e:
        logger.error(f"Error getting session messages: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to retrieve session messages")


# Update session title
@travel_router.put("/chat/session/{session_id}/title")
async def update_session_title(
    session_id: str = Path(..., description="Session identifier"),
    request: UpdateSessionTitleRequest = ...
):
    """Update the title of a chat session"""
    try:
        success = await chat_memory_service.update_session_title(
            session_id=session_id,
            title=request.title
        )
        
        if success:
            return {"message": "Session title updated successfully", "session_id": session_id}
        else:
            raise HTTPException(status_code=404, detail="Session not found")
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating session title: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to update session title")


# Delete a session
@travel_router.delete("/chat/session/{session_id}")
async def delete_session(
    session_id: str = Path(..., description="Session identifier")
):
    """Delete a chat session and all its messages"""
    try:
        success = await chat_memory_service.delete_session(session_id)
        
        if success:
            return {"message": "Session deleted successfully", "session_id": session_id}
        else:
            raise HTTPException(status_code=404, detail="Session not found")
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting session: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to delete session")


# Get memory statistics
@travel_router.get("/chat/stats", response_model=ChatMemoryStatsResponse)
async def get_chat_memory_stats():
    """Get chat memory service statistics"""
    try:
        stats = await chat_memory_service.get_stats()
        return ChatMemoryStatsResponse(**stats)
        
    except Exception as e:
        logger.error(f"Error getting chat memory stats: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to retrieve chat memory statistics")


# Health check endpoint
@travel_router.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint"""
    try:
        # Check chat memory service
        memory_stats = await chat_memory_service.get_stats()
        
        # Check travel service (if it has a health check method)
        travel_service_healthy = True
        try:
            # Add travel service health check if available
            pass
        except Exception:
            travel_service_healthy = False
        
        overall_status = "healthy" if memory_stats.get("connected", False) and travel_service_healthy else "unhealthy"
        
        return HealthResponse(
            status=overall_status,
            service="Travel Chat API",
            details={
                "chat_memory": {
                    "connected": memory_stats.get("connected", False),
                    "total_sessions": memory_stats.get("total_sessions", 0),
                    "active_sessions": memory_stats.get("active_sessions", 0)
                },
                "travel_service": {
                    "status": "healthy" if travel_service_healthy else "unhealthy"
                },
                "request_metrics": request_metrics
            }
        )
        
    except Exception as e:
        logger.error(f"Health check failed: {str(e)}")
        return HealthResponse(
            status="unhealthy",
            service="Travel Chat API",
            details={"error": str(e)}
        )


# Service metrics endpoint
@travel_router.get("/metrics", response_model=ServiceMetrics)
async def get_service_metrics():
    """Get service metrics"""
    try:
        memory_stats = await chat_memory_service.get_stats()
        
        return ServiceMetrics(
            total_requests=request_metrics["total_requests"],
            successful_requests=request_metrics["successful_requests"],
            failed_requests=request_metrics["failed_requests"],
            timeout_requests=request_metrics["timeout_requests"],
            active_requests=request_metrics["active_requests"],
            memory_stats=memory_stats
        )
        
    except Exception as e:
        logger.error(f"Error getting service metrics: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to retrieve service metrics")


# # Helper function for cleanup
# async def cleanup_old_requests():
#     """Background task to cleanup old request data"""
#     try:
#         # Remove old entries from active_requests
#         current_time = time.time()
#         expired_requests = [
#             req_id for req_id, req_time in active_requests.items()
#             if current_time - req_time > 3600  # 1 hour
#         ]
        
#         for req_id in expired_requests:
#             active_requests.pop(req_id, None)
            
#         # Trigger chat memory cleanup
#         await chat_memory_service.cleanup_old_sessions()
        
#     except Exception as e:
#         logger.error(f"Error in cleanup task: {str(e)}")


# # Helper function for streaming (needs to be implemented based on your travel_service)
# async def generate_streaming_response(
#     query: str, 
#     request_id: str, 
#     session_id: str,
#     user_id: str,
#     use_memory: bool = True,
#     max_context_messages: int = 10,
#     timeout: Optional[float] = None
# ) -> AsyncGenerator[str, None]:
#     """Generate streaming response for travel queries"""
#     try:
#         # This is a placeholder - implement based on your travel_service streaming capabilities
#         # For now, we'll simulate streaming by yielding the complete response
        
#         content, final_session_id, context_used = await travel_service.get_itinerary(
#             query,
#             session_id=session_id,
#             user_id=user_id,
#             use_memory=use_memory,
#             max_context_messages=max_context_messages
#         )
        
#         # Simulate streaming by breaking content into chunks
#         words = content.split()
#         chunk_size = 10
        
#         for i in range(0, len(words), chunk_size):
#             chunk = " ".join(words[i:i + chunk_size])
#             if chunk:
#                 yield f"data: {json.dumps({'chunk': chunk, 'is_complete': False, 'session_id': final_session_id})}\n\n"
#                 await asyncio.sleep(0.1)  # Small delay for streaming effect
        
#         # Final chunk
#         yield f"data: {json.dumps({'chunk': '', 'is_complete': True, 'session_id': final_session_id, 'context_used': context_used})}\n\n"
        
#     except Exception as e:
#         logger.error(f"Error in streaming response: {str(e)}")
#         yield f"data: {json.dumps({'error': str(e), 'is_complete': True})}\n\n"