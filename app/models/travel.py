# app/models/travel.py
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime


class TravelRequest(BaseModel):
    """Travel planning request model"""
    query: str = Field(..., description="User's travel query", min_length=1, max_length=1000)
    user_id: Optional[str] = Field(None, description="Optional user identifier")
    session_id: Optional[str] = Field(None, description="Chat session ID for memory")
    preferences: Optional[Dict[str, Any]] = Field(None, description="User preferences")
    timeout: Optional[float] = Field(
        None, 
        description="Request timeout in seconds", 
        ge=5.0, 
        le=300.0
    )
    priority: Optional[str] = Field(
        "normal", 
        description="Request priority: low, normal, high",
        pattern="^(low|normal|high)$"
    )
    use_memory: bool = Field(True, description="Whether to use chat memory")
    max_context_messages: Optional[int] = Field(10, description="Maximum context messages to use")


class TravelResponse(BaseModel):
    """Travel planning response model"""
    status: str = Field(..., description="Response status")
    message: str = Field(..., description="Response message")
    itinerary: Optional[str] = Field(None, description="Generated travel itinerary")
    request_id: Optional[str] = Field(None, description="Request identifier")
    session_id: Optional[str] = Field(None, description="Chat session ID")
    created_at: datetime = Field(default_factory=datetime.now)
    processing_time: Optional[float] = Field(None, description="Processing time in seconds")
    timeout_occurred: bool = Field(False, description="Whether a timeout occurred")
    retry_count: Optional[int] = Field(None, description="Number of retries attempted")
    context_used: bool = Field(False, description="Whether conversation context was used")
    context_messages_count: Optional[int] = Field(None, description="Number of context messages used")


class StreamingTravelResponse(BaseModel):
    """Streaming travel response model"""
    chunk: str = Field(..., description="Response chunk")
    is_complete: bool = Field(False, description="Whether response is complete")
    request_id: Optional[str] = Field(None, description="Request identifier")
    session_id: Optional[str] = Field(None, description="Chat session ID")
    elapsed_time: Optional[float] = Field(None, description="Elapsed time in seconds")
    chunk_index: Optional[int] = Field(None, description="Chunk sequence number")
    context_used: bool = Field(False, description="Whether conversation context was used")


class ErrorResponse(BaseModel):
    """Error response model"""
    error: str = Field(..., description="Error message")
    detail: Optional[str] = Field(None, description="Detailed error information")
    request_id: Optional[str] = Field(None, description="Request identifier")
    session_id: Optional[str] = Field(None, description="Chat session ID")
    error_type: Optional[str] = Field(None, description="Type of error (timeout, connection, etc.)")
    retry_suggested: bool = Field(False, description="Whether retrying is suggested")
    timestamp: datetime = Field(default_factory=datetime.now)


class HealthResponse(BaseModel):
    """Health check response model"""
    status: str = Field(..., description="Overall health status")
    service: str = Field(..., description="Service name")
    timestamp: datetime = Field(default_factory=datetime.now)
    details: Dict[str, Any] = Field(..., description="Detailed health information")
    response_time: Optional[float] = Field(None, description="Health check response time")


class ServiceMetrics(BaseModel):
    """Service metrics model"""
    total_requests: int = Field(0, description="Total number of requests")
    successful_requests: int = Field(0, description="Number of successful requests")
    failed_requests: int = Field(0, description="Number of failed requests")
    timeout_requests: int = Field(0, description="Number of timed out requests")
    active_requests: int = Field(0, description="Number of currently active requests")
    average_response_time: Optional[float] = Field(None, description="Average response time")
    uptime: Optional[float] = Field(None, description="Service uptime in seconds")
    memory_stats: Optional[Dict[str, Any]] = Field(None, description="Chat memory statistics")
    last_updated: datetime = Field(default_factory=datetime.now)


class RequestStatus(BaseModel):
    """Request status model for tracking"""
    request_id: str = Field(..., description="Request identifier")
    session_id: Optional[str] = Field(None, description="Chat session ID")
    status: str = Field(..., description="Current status")
    created_at: datetime = Field(default_factory=datetime.now)
    elapsed_time: Optional[float] = Field(None, description="Elapsed time in seconds")
    query_preview: Optional[str] = Field(None, description="Preview of the query")
    estimated_completion: Optional[datetime] = Field(None, description="Estimated completion time")


class CancellationResponse(BaseModel):
    """Request cancellation response"""
    request_id: str = Field(..., description="Request identifier")
    session_id: Optional[str] = Field(None, description="Chat session ID")
    message: str = Field(..., description="Cancellation message")
    was_active: bool = Field(..., description="Whether request was active when cancelled")
    timestamp: datetime = Field(default_factory=datetime.now)


# New models for chat memory management
class ChatSessionRequest(BaseModel):
    """Request to create a new chat session"""
    user_id: Optional[str] = Field(None, description="User identifier")
    title: Optional[str] = Field(None, description="Session title")
    metadata: Optional[Dict[str, Any]] = Field(None, description="Session metadata")


class ChatSessionResponse(BaseModel):
    """Response for chat session operations"""
    session_id: str = Field(..., description="Session identifier")
    title: Optional[str] = Field(None, description="Session title")
    user_id: Optional[str] = Field(None, description="User identifier")
    created_at: datetime = Field(..., description="Creation timestamp")
    last_activity: datetime = Field(..., description="Last activity timestamp")
    total_messages: int = Field(0, description="Total message count")
    is_active: bool = Field(True, description="Whether session is active")


class ChatHistoryResponse(BaseModel):
    """Response for chat history requests"""
    session_id: str = Field(..., description="Session identifier")
    messages: List[Dict[str, Any]] = Field(..., description="Chat messages")
    total_messages: int = Field(..., description="Total message count")
    estimated_tokens: Optional[int] = Field(None, description="Estimated token count")
    has_more: bool = Field(False, description="Whether more messages exist")


class ChatMemoryStatsResponse(BaseModel):
    """Response for chat memory statistics"""
    total_sessions: int = Field(..., description="Total number of sessions")
    active_sessions: int = Field(..., description="Number of active sessions")
    total_messages: int = Field(..., description="Total number of messages")
    recent_active_sessions: int = Field(..., description="Recently active sessions")
    connected: bool = Field(..., description="Database connection status")
    timestamp: datetime = Field(..., description="Statistics timestamp")


class UpdateSessionTitleRequest(BaseModel):
    """Request to update session title"""
    title: str = Field(..., description="New session title", min_length=1, max_length=200)


# Enhanced chat request model with memory support
class ChatRequest(BaseModel):
    """Enhanced chat request with memory support"""
    query: str = Field(..., min_length=1, max_length=1000)
    user_id: Optional[str] = Field(None, description="User identifier for session management")
    session_id: Optional[str] = Field(None, description="Existing session ID to continue conversation")
    use_memory: bool = Field(True, description="Whether to use conversation memory")
    max_context_messages: Optional[int] = Field(10, description="Maximum context messages", ge=1, le=50)
    create_new_session: bool = Field(False, description="Force create new session even if session_id provided")


class ChatResponse(BaseModel):
    """Enhanced chat response with memory information"""
    status: str = Field(..., description="Response status")
    message: str = Field(..., description="Response message")
    content: Optional[str] = Field(None, description="Response content")
    request_id: Optional[str] = Field(None, description="Request identifier")
    session_id: Optional[str] = Field(None, description="Chat session ID")
    created_at: datetime = Field(default_factory=datetime.now)
    processing_time: Optional[float] = Field(None, description="Processing time in seconds")
    context_used: bool = Field(False, description="Whether conversation context was used")
    context_messages_count: Optional[int] = Field(None, description="Number of context messages used")
    is_new_session: bool = Field(False, description="Whether this is a new session")
    timeout_occurred: bool = Field(False, description="Whether a timeout occurred")


# New models for simplified chat
class SimpleChatRequest(BaseModel):
    """Simplified chat request model"""
    user_id: str = Field(..., description="User identifier for maintaining chat history")
    query: str = Field(..., description="User's travel query", min_length=1, max_length=1000)


class SimpleChatResponse(BaseModel):
    """Simplified chat response model"""
    status: str = Field(..., description="Response status")
    message: str = Field(..., description="Response message")
    content: Optional[str] = Field(None, description="Response content")
    session_id: str = Field(..., description="Chat session ID")
    created_at: datetime = Field(default_factory=datetime.now)
    processing_time: Optional[float] = Field(None, description="Processing time in seconds")
    context_used: bool = Field(False, description="Whether conversation context was used")
    context_messages_count: Optional[int] = Field(None, description="Number of context messages used")


class UserIdResponse(BaseModel):
    """Response model for user ID generation"""
    user_id: str = Field(..., description="Generated user identifier")
    created_at: datetime = Field(default_factory=datetime.now)
    expires_info: str = Field(..., description="Information about user ID expiration")