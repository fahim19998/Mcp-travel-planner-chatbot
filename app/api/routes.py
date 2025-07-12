# app/api/routes.py
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
import json
import uuid
from typing import AsyncGenerator, Optional

from pydantic import BaseModel

class ChatRequest(BaseModel):
    query: str

from app.models.travel import TravelResponse, ErrorResponse
from app.services.travel_service import travel_service
from app.core.logging import logger

travel_router = APIRouter()


async def generate_streaming_response(user_query: str, request_id: str) -> AsyncGenerator[str, None]:
    """Generate streaming response for travel planning"""
    try:
        async for chunk in travel_service.get_itinerary_stream(user_query):
            response_chunk = {
                "chunk": chunk,
                "is_complete": False,
                "request_id": request_id
            }
            yield f"data: {json.dumps(response_chunk)}\n\n"
        
        # Send completion signal
        final_chunk = {
            "chunk": "",
            "is_complete": True,
            "request_id": request_id
        }
        yield f"data: {json.dumps(final_chunk)}\n\n"
        
    except Exception as e:
        logger.error(f"Error in streaming response: {str(e)}")
        error_chunk = {
            "error": str(e),
            "is_complete": True,
            "request_id": request_id
        }
        yield f"data: {json.dumps(error_chunk)}\n\n"


@travel_router.post("/chat")
async def travel_chat(
    request: ChatRequest,
    stream: bool = Query(False, description="Enable streaming response")
):
    """
    Single chat endpoint for travel planning
    
    Args:
        request: Chat request with only query parameter
        stream: If True, returns Server-Sent Events stream; if False, returns complete response
    
    Returns:
        StreamingResponse: If stream=True, returns SSE stream with travel planning progress
        TravelResponse: If stream=False, returns complete travel itinerary
    """
    request_id = str(uuid.uuid4())
    
    logger.info(f"Received travel chat request: {request.query} (ID: {request_id}, Stream: {stream})")
    
    try:
        if stream:
            # Return streaming response
            return StreamingResponse(
                generate_streaming_response(request.query, request_id),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Headers": "Cache-Control"
                }
            )
        else:
            # Return complete response
            itinerary = await travel_service.get_itinerary(request.query)
            
            return TravelResponse(
                status="success",
                message="Travel itinerary generated successfully",
                itinerary=itinerary,
                request_id=request_id
            )
            
    except Exception as e:
        logger.error(f"Error in travel_chat: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@travel_router.get("/health")
async def health_check():
    """Health check endpoint for travel service"""
    return {"status": "healthy", "service": "travel_planner"}


@travel_router.get("/")
async def travel_root():
    """Travel API root endpoint"""
    return {
        "message": "Travel Planner API",
        "endpoints": {
            "POST /chat": "Single chat endpoint for travel planning",
            "POST /chat?stream=true": "Streaming chat for travel planning",
            "POST /chat?stream=false": "Complete response chat for travel planning",
            "GET /health": "Health check"
        }
    }