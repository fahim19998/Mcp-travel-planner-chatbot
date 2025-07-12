# app/models/travel.py
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime


class TravelRequest(BaseModel):
    """Travel planning request model"""
    query: str = Field(..., description="User's travel query")
    user_id: Optional[str] = Field(None, description="Optional user identifier")
    preferences: Optional[Dict[str, Any]] = Field(None, description="User preferences")


class TravelResponse(BaseModel):
    """Travel planning response model"""
    status: str = Field(..., description="Response status")
    message: str = Field(..., description="Response message")
    itinerary: Optional[str] = Field(None, description="Generated travel itinerary")
    request_id: Optional[str] = Field(None, description="Request identifier")
    created_at: datetime = Field(default_factory=datetime.now)


class StreamingTravelResponse(BaseModel):
    """Streaming travel response model"""
    chunk: str = Field(..., description="Response chunk")
    is_complete: bool = Field(False, description="Whether response is complete")
    request_id: Optional[str] = Field(None, description="Request identifier")


class ErrorResponse(BaseModel):
    """Error response model"""
    error: str = Field(..., description="Error message")
    detail: Optional[str] = Field(None, description="Detailed error information")
    request_id: Optional[str] = Field(None, description="Request identifier")