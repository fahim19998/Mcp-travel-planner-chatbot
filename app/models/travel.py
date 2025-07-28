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
    """Chat request model for HVAR Local Guide virtual assistant"""
    query: str = Field(..., description="User's travel planning query", min_length=1, max_length=2000)
    context_messages: Optional[List[ChatMessage]] = Field(
        None, 
        description="Previous conversation messages from browser cache",
        max_items=20
    )

class ChatResponse(BaseModel):
    """Chat response model for HVAR Local Guide virtual assistant"""
    status: str = Field(..., description="Response status: success, error, or timeout")
    message: str = Field(..., description="Status message")
    content: str = Field(..., description="Travel planning response content with HVAR Local Guide recommendations")
    processing_time: float = Field(..., description="Processing time in seconds")
    context_used: bool = Field(False, description="Whether conversation context was used")
    context_messages_count: int = Field(0, description="Number of context messages used")
    hvar_related: Optional[bool] = Field(None, description="Whether query was related to Hvar or local services")
    timestamp: float = Field(default_factory=time.time, description="Response timestamp")

class StreamChunk(BaseModel):
    """Streaming response chunk model for HVAR Local Guide assistant"""
    chunk: str = Field(..., description="Content chunk")
    is_complete: bool = Field(False, description="Whether streaming is complete")
    request_id: str = Field(..., description="Unique request identifier")
    elapsed_time: float = Field(..., description="Elapsed time since request started")
    chunk_index: int = Field(..., description="Index of this chunk")
    context_used: bool = Field(False, description="Whether context was used")
    error: Optional[str] = Field(None, description="Error message if any")
    error_type: Optional[str] = Field(None, description="Type of error")
    retry_suggested: Optional[bool] = Field(None, description="Whether retry is suggested")
    hvar_branded: Optional[bool] = Field(None, description="Whether response includes HVAR Local Guide branding")

class HealthResponse(BaseModel):
    """Health check response model for HVAR Local Guide service"""
    service: str = Field(..., description="Service status")
    hvar_rag: Optional[str] = Field(None, description="HVAR Local Guide RAG system status")
    mcp_server: str = Field(..., description="MCP server status")
    openai_client: str = Field(..., description="OpenAI client status")
    timestamp: float = Field(..., description="Health check timestamp")

class ServiceMetrics(BaseModel):
    """Service metrics model for HVAR Local Guide"""
    total_requests: int = Field(0, description="Total requests processed")
    successful_requests: int = Field(0, description="Successful requests")
    failed_requests: int = Field(0, description="Failed requests")
    timeout_requests: int = Field(0, description="Timed out requests")
    hvar_related_requests: Optional[int] = Field(0, description="Requests related to Hvar or local services")
    uptime_seconds: float = Field(..., description="Service uptime in seconds")
    active_requests: int = Field(0, description="Currently active requests")

class ErrorResponse(BaseModel):
    """Error response model with HVAR Local Guide contact information"""
    error: str = Field(..., description="Error message")
    error_type: str = Field(..., description="Type of error")
    timestamp: float = Field(default_factory=time.time, description="Error timestamp")
    retry_suggested: bool = Field(False, description="Whether retry is suggested")
    suggestions: Optional[List[str]] = Field(None, description="Suggestions to resolve the error")
    hvar_contact: Optional[Dict[str, Any]] = Field(None, description="HVAR Local Guide contact information for direct assistance")

class HVARServiceInfo(BaseModel):
    """Model for HVAR Local Guide service information"""
    service_name: str = Field(..., description="Service name")
    description: str = Field(..., description="Service description")
    destinations: Optional[List[str]] = Field(None, description="Available destinations")
    features: Optional[List[str]] = Field(None, description="Service features")
    contact_required: bool = Field(True, description="Whether direct contact is required for booking")

class HVARContactInfo(BaseModel):
    """Contact information model for HVAR Local Guide"""
    website: str = Field(..., description="Official website URL")
    whatsapp: List[str] = Field(..., description="WhatsApp contact numbers")
    emails: List[str] = Field(..., description="Email addresses")
    booking_recommended: bool = Field(True, description="Whether direct booking is recommended")

class HVARBookingReminder(BaseModel):
    """Booking reminder model for HVAR Local Guide responses"""
    message: str = Field(..., description="Booking reminder message")
    contact_info: HVARContactInfo = Field(..., description="Contact information")
    urgency: str = Field(default="normal", description="Urgency level: low, normal, high")

# HVAR Local Guide specific service models
class BoatExcursion(BaseModel):
    """Boat excursion service model"""
    destinations: List[str] = Field(default=[
        "Golden Horn (Zlatni rat)",
        "Pakleni Islands", 
        "Blue Cave (Modra špilja)",
        "Island Biševo & Komiža",
        "Hidden beaches & local restaurant tours"
    ])
    tour_types: List[str] = Field(default=["Private tours", "Shared tours"])
    includes: List[str] = Field(default=["Local skipper", "Optional lunch stops"])

class TransferService(BaseModel):
    """Transfer service model"""
    types: List[str] = Field(default=[
        "Speedboat transfers Hvar ↔ Split Airport",
        "Private transfers on Hvar island (car/van)"
    ])

class GuidedTour(BaseModel):
    """Guided tour service model"""
    tours: List[str] = Field(default=[
        "Hvar Old Town & Fortress Fortica",
        "Stari Grad & Petar Hektorović Castle",
        "Cultural & museum visits"
    ])
    guide_type: str = Field(default="Licensed guide")

class GastronomyTour(BaseModel):
    """Gastronomy and wine tour service model"""
    experiences: List[str] = Field(default=[
        "Visits to local family farms (OPG)",
        "Wine & olive oil tastings",
        "Traditional food experiences"
    ])

class AccommodationService(BaseModel):
    """Accommodation service model"""
    types: List[str] = Field(default=[
        "Private apartments",
        "Boutique-style stays across the island"
    ])

class HVARServices(BaseModel):
    """Complete HVAR Local Guide services model"""
    boat_excursions: BoatExcursion = Field(default_factory=BoatExcursion)
    transfers: TransferService = Field(default_factory=TransferService)
    guided_tours: GuidedTour = Field(default_factory=GuidedTour)
    gastronomy_wine: GastronomyTour = Field(default_factory=GastronomyTour)
    accommodation: AccommodationService = Field(default_factory=AccommodationService)
    contact: HVARContactInfo