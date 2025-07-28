# app/models/travel.py
from pydantic import BaseModel, Field
from typing import List, Dict, Optional, Any
from datetime import datetime
import time

class ChatMessage(BaseModel):
    """Individual chat message model for browser cache"""
    role: str = Field(..., description="Message role: user or assistant")
    content: str = Field(..., description="Message content")
    timestamp: float = Field(default_factory=time.time, description="Unix timestamp")

class ChatRequest(BaseModel):
    """Simple chat request model"""
    query: str = Field(..., description="User's travel planning query", min_length=1, max_length=2000)
    context_messages: Optional[List[ChatMessage]] = Field(
        None, 
        description="Previous conversation messages from browser cache",
        max_items=20
    )

class ChatResponse(BaseModel):
    """Simple chat response model"""
    status: str = Field(..., description="Response status: success, error, or timeout")
    message: str = Field(..., description="Status message")
    content: str = Field(..., description="Travel planning response content")
    processing_time: float = Field(..., description="Processing time in seconds")
    context_used: bool = Field(False, description="Whether conversation context was used")
    context_messages_count: int = Field(0, description="Number of context messages used")
    timestamp: float = Field(default_factory=time.time, description="Response timestamp")

class StreamChunk(BaseModel):
    """Streaming response chunk model"""
    chunk: str = Field(..., description="Content chunk")
    is_complete: bool = Field(False, description="Whether streaming is complete")
    request_id: str = Field(..., description="Unique request identifier")
    elapsed_time: float = Field(..., description="Elapsed time since request started")
    chunk_index: int = Field(..., description="Index of this chunk")
    context_used: bool = Field(False, description="Whether context was used")
    error: Optional[str] = Field(None, description="Error message if any")
    error_type: Optional[str] = Field(None, description="Type of error")
    retry_suggested: Optional[bool] = Field(None, description="Whether retry is suggested")

class HealthResponse(BaseModel):
    """Health check response model"""
    service: str = Field(..., description="Service status")
    mcp_server: str = Field(..., description="MCP server status")
    openai_client: str = Field(..., description="OpenAI client status")
    timestamp: float = Field(..., description="Health check timestamp")

class ServiceMetrics(BaseModel):
    """Service metrics model"""
    total_requests: int = Field(0, description="Total requests processed")
    successful_requests: int = Field(0, description="Successful requests")
    failed_requests: int = Field(0, description="Failed requests")
    timeout_requests: int = Field(0, description="Timed out requests")
    uptime_seconds: float = Field(..., description="Service uptime in seconds")
    active_requests: int = Field(0, description="Currently active requests")

class ErrorResponse(BaseModel):
    """Error response model"""
    error: str = Field(..., description="Error message")
    error_type: str = Field(..., description="Type of error")
    timestamp: float = Field(default_factory=time.time, description="Error timestamp")
    retry_suggested: bool = Field(False, description="Whether retry is suggested")
    suggestions: Optional[List[str]] = Field(None, description="Suggestions to resolve the error")