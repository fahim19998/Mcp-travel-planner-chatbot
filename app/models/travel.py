# app/models/travel.py
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime


class TravelRequest(BaseModel):
    """Travel planning request model"""
    query: str = Field(..., description="User's travel query", min_length=1, max_length=1000)
    user_id: Optional[str] = Field(None, description="Optional user identifier")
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


class TravelResponse(BaseModel):
    """Travel planning response model"""
    status: str = Field(..., description="Response status")
    message: str = Field(..., description="Response message")
    itinerary: Optional[str] = Field(None, description="Generated travel itinerary")
    request_id: Optional[str] = Field(None, description="Request identifier")
    created_at: datetime = Field(default_factory=datetime.now)
    processing_time: Optional[float] = Field(None, description="Processing time in seconds")
    timeout_occurred: bool = Field(False, description="Whether a timeout occurred")
    retry_count: Optional[int] = Field(None, description="Number of retries attempted")


class StreamingTravelResponse(BaseModel):
    """Streaming travel response model"""
    chunk: str = Field(..., description="Response chunk")
    is_complete: bool = Field(False, description="Whether response is complete")
    request_id: Optional[str] = Field(None, description="Request identifier")
    elapsed_time: Optional[float] = Field(None, description="Elapsed time in seconds")
    chunk_index: Optional[int] = Field(None, description="Chunk sequence number")


class ErrorResponse(BaseModel):
    """Error response model"""
    error: str = Field(..., description="Error message")
    detail: Optional[str] = Field(None, description="Detailed error information")
    request_id: Optional[str] = Field(None, description="Request identifier")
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
    last_updated: datetime = Field(default_factory=datetime.now)


class RequestStatus(BaseModel):
    """Request status model for tracking"""
    request_id: str = Field(..., description="Request identifier")
    status: str = Field(..., description="Current status")
    created_at: datetime = Field(default_factory=datetime.now)
    elapsed_time: Optional[float] = Field(None, description="Elapsed time in seconds")
    query_preview: Optional[str] = Field(None, description="Preview of the query")
    estimated_completion: Optional[datetime] = Field(None, description="Estimated completion time")


class CancellationResponse(BaseModel):
    """Request cancellation response"""
    request_id: str = Field(..., description="Request identifier")
    message: str = Field(..., description="Cancellation message")
    was_active: bool = Field(..., description="Whether request was active when cancelled")
    timestamp: datetime = Field(default_factory=datetime.now)