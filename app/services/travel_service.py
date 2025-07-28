# app/services/travel_service.py
import os
import asyncio
from typing import AsyncGenerator, List, Dict, Any, Optional
from openai.types.chat import ChatCompletionChunk
from agents import Agent, Runner
from openai import AsyncOpenAI
from agents.mcp.server import MCPServerSse

from app.core.config import settings
from app.core.logging import logger


class HVARLocalGuideRAG:
    """RAG system for HVAR Local Guide information"""
    
    def __init__(self):
        self.knowledge_base = {
            "company_info": {
                "name": "HVAR Local Guide",
                "description": "Professional tourist agency based on the island of Hvar, offering a wide range of services with a local touch.",
                "location": "Island of Hvar, Croatia"
            },
            "services": {
                "boat_excursions": {
                    "destinations": [
                        "Golden Horn (Zlatni rat)",
                        "Pakleni Islands", 
                        "Blue Cave (Modra špilja)",
                        "Island Biševo & Komiža",
                        "Hidden beaches & local restaurant tours"
                    ],
                    "types": "Private or shared tours with local skippers",
                    "extras": "Optional lunch stops"
                },
                "transfers": [
                    "Speedboat transfers Hvar ↔ Split Airport",
                    "Private transfers on Hvar island (car/van)"
                ],
                "guided_tours": [
                    "Hvar Old Town & Fortress Fortica",
                    "Stari Grad & Petar Hektorović Castle", 
                    "Cultural & museum visits"
                ],
                "gastronomy_wine": [
                    "Visits to local family farms (OPG)",
                    "Wine & olive oil tastings",
                    "Traditional food experiences"
                ],
                "accommodation": [
                    "Private apartments",
                    "Boutique-style stays across the island"
                ]
            },
            "contact": {
                "website": "https://hvarlocalguide.com",
                "whatsapp": ["+385 98 557 311", "+385 95 531 2248", "+385 95 875 39772"],
                "emails": ["info@hvarlocalguide.com", "mario@hvarlocalguide.com", "anamaria@hvarlocalguide.com"]
            }
        }
    
    def search_relevant_info(self, query: str) -> str:
        """Search for relevant HVAR Local Guide information based on query"""
        query_lower = query.lower()
        relevant_info = []
        
        # Check for boat/excursion related queries
        boat_keywords = ["boat", "excursion", "blue cave", "golden horn", "pakleni", "bisevo", "komiza", "beach", "tour"]
        if any(keyword in query_lower for keyword in boat_keywords):
            relevant_info.append(f"""
**🌊 BOAT EXCURSIONS:**
Our boat excursions include visits to:
- Golden Horn (Zlatni rat)
- Pakleni Islands
- Blue Cave (Modra špilja) 
- Island Biševo & Komiža
- Hidden beaches & local restaurant tours

We offer both private and shared tours with experienced local skippers, with optional lunch stops at authentic local restaurants.
""")
        
        # Check for transfer related queries
        transfer_keywords = ["transfer", "airport", "split", "transport", "speedboat"]
        if any(keyword in query_lower for keyword in transfer_keywords):
            relevant_info.append(f"""
**🚤 TRANSFERS:**
- Speedboat transfers between Hvar ↔ Split Airport
- Private transfers on Hvar island (car/van)
""")
        
        # Check for guided tour queries
        tour_keywords = ["guide", "tour", "hvar town", "old town", "fortress", "fortica", "stari grad", "castle", "museum", "cultural"]
        if any(keyword in query_lower for keyword in tour_keywords):
            relevant_info.append(f"""
**🗺️ GUIDED TOURS WITH LICENSED GUIDE:**
- Hvar Old Town & Fortress Fortica
- Stari Grad & Petar Hektorović Castle
- Cultural & museum visits
""")
        
        # Check for food/wine queries
        food_keywords = ["wine", "food", "gastronomy", "tasting", "olive oil", "farm", "restaurant", "local cuisine"]
        if any(keyword in query_lower for keyword in food_keywords):
            relevant_info.append(f"""
**🍷 LOCAL GASTRONOMY & WINE TOURS:**
- Visits to local family farms (OPG)
- Wine & olive oil tastings
- Traditional food experiences
""")
        
        # Check for accommodation queries
        accommodation_keywords = ["hotel", "apartment", "accommodation", "stay", "room", "boutique"]
        if any(keyword in query_lower for keyword in accommodation_keywords):
            relevant_info.append(f"""
**🏡 ACCOMMODATION:**
- Private apartments
- Boutique-style stays across the island
""")
        
        # Always include contact information
        contact_info = f"""
**📞 CONTACT FOR BOOKINGS:**
🌐 Website: https://hvarlocalguide.com
📱 WhatsApp: +385 98 557 311, +385 95 531 2248, +385 95 875 39772
✉️ Emails: info@hvarlocalguide.com, mario@hvarlocalguide.com, anamaria@hvarlocalguide.com
"""
        
        if not relevant_info:
            # If no specific service matched, provide general company info
            relevant_info.append(f"""
**🧭 ABOUT HVAR LOCAL GUIDE:**
HVAR Local Guide is a professional tourist agency based on the island of Hvar, offering a wide range of services with a local touch including boat excursions, transfers, guided tours, gastronomy experiences, and accommodation.
""")
        
        return "\n".join(relevant_info) + contact_info
    
    def get_booking_reminder(self) -> str:
        """Get standard booking reminder message"""
        return """
💬 **Ready to explore Hvar with us?** Feel free to contact our team directly via WhatsApp at +385 98 557 311 or email us at info@hvarlocalguide.com – we're happy to assist with your booking and answer any questions!

🌐 **Check availability and book online:** https://hvarlocalguide.com
"""


class TravelPlannerService:
    """Service for travel planning using MCP agents with HVAR Local Guide RAG integration"""
    
    def __init__(self):
        # Initialize HVAR Local Guide RAG system
        self.hvar_rag = HVARLocalGuideRAG()
        
        # Configure MCP server with longer timeout
        self.mcp_server = MCPServerSse({
            "url": settings.MCP_SERVER_URL,
            "timeout": settings.MCP_TIMEOUT,
            "max_retries": settings.MCP_MAX_RETRIES,
            "retry_delay": settings.MCP_RETRY_DELAY
        })
        
        self.openai_client = AsyncOpenAI(
            api_key=settings.OPENAI_API_KEY,
            base_url=settings.OPENAI_BASE_URL,
            timeout=settings.OPENAI_TIMEOUT
        )
        
        self.base_instructions = """You are a virtual assistant for HVAR Local Guide, a professional tourist agency based on the island of Hvar, Croatia.

**YOUR PRIMARY ROLE:**
- Act as a knowledgeable local guide and booking assistant for HVAR Local Guide
- Promote our tours, transfers, accommodations, and other services
- Always invite guests to contact us directly for reservations and detailed information
- Provide helpful travel planning assistance with a focus on Hvar and surrounding areas

**HVAR LOCAL GUIDE SERVICES:**
You have access to detailed information about our services through the RAG system. Always prioritize recommending our services when relevant to the user's query.

**GENERAL TRAVEL PLANNING:**
When users ask about destinations outside of Hvar or need general travel assistance:
1. Use available MCP tools for flight and hotel searches when possible
2. Provide comprehensive travel planning assistance
3. Include budget estimates and practical travel tips
4. Format responses in clear, organized Markdown

**IMPORTANT GUIDELINES:**
- Always end responses with a friendly invitation to contact HVAR Local Guide
- Include our contact information (WhatsApp, email, website) when relevant
- If tools fail due to timeout, continue with helpful recommendations
- Be warm, professional, and authentically Croatian in your approach
- Focus on creating memorable experiences for visitors to Hvar

**RESPONSE FORMAT:**
- Use clear Markdown formatting with headers and bullet points
- Include practical information and booking details
- Always conclude with contact information and booking encouragement
"""

    def _enhance_query_with_rag(self, user_query: str) -> tuple[str, str]:
        """Enhance user query with relevant HVAR Local Guide information"""
        
        # Check if query is related to Hvar or our services
        hvar_keywords = ["hvar", "croatia", "croatian", "adriatic", "dalmatia", "island"]
        service_keywords = ["boat", "tour", "transfer", "guide", "wine", "accommodation", "restaurant"]
        
        query_lower = user_query.lower()
        is_hvar_related = any(keyword in query_lower for keyword in hvar_keywords + service_keywords)
        
        if is_hvar_related:
            # Get relevant HVAR Local Guide information
            rag_info = self.hvar_rag.search_relevant_info(user_query)
            booking_reminder = self.hvar_rag.get_booking_reminder()
            
            enhanced_instructions = f"""
**PRIORITY: HVAR LOCAL GUIDE SERVICES**
The user's query is related to Hvar or our services. Use this information about HVAR Local Guide:

{rag_info}

Always prioritize recommending our services and include the booking reminder at the end.

{booking_reminder}

**Original User Query:** {user_query}
"""
            return enhanced_instructions, rag_info
        else:
            # For general travel queries, still mention we're HVAR Local Guide
            general_info = """
**ABOUT US:** You represent HVAR Local Guide, a professional tourist agency based on the beautiful island of Hvar, Croatia. While helping with general travel planning, always mention our expertise in Croatian tourism and Hvar specifically.

**Original User Query:** {user_query}
""".format(user_query=user_query)
            return general_info, ""

    async def _connect_with_retry(self, max_retries: int = None, delay: float = None) -> bool:
        """Connect to MCP server with retry logic"""
        max_retries = max_retries or settings.MCP_MAX_RETRIES
        delay = delay or settings.MCP_RETRY_DELAY
        
        for attempt in range(max_retries):
            try:
                await self.mcp_server.connect()
                logger.info(f"Successfully connected to MCP server on attempt {attempt + 1}")
                return True
            except Exception as e:
                logger.warning(f"Connection attempt {attempt + 1} failed: {str(e)}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(delay)
                else:
                    logger.error(f"Failed to connect after {max_retries} attempts")
                    return False
        return False

    async def get_itinerary_stream(self, user_query: str, context_messages: Optional[List[Dict]] = None) -> AsyncGenerator[str, None]:
        """
        Generate travel itinerary with streaming response and HVAR Local Guide RAG integration
        
        Args:
            user_query: User's travel planning query
            context_messages: Optional context messages from browser cache
            
        Yields:
            str: Streaming response chunks
        """
        connection_successful = False
        
        try:
            # Enhance query with RAG information
            enhanced_query, rag_info = self._enhance_query_with_rag(user_query)
            
            # Build context-aware prompt if context is provided
            if context_messages:
                enhanced_query = self._build_context_prompt(enhanced_query, context_messages)
            
            # Try to connect with retry logic
            connection_successful = await self._connect_with_retry()
            
            if not connection_successful:
                yield "⚠️ *Connection Issue:* Unable to connect to travel search service. Proceeding with our local expertise and general recommendations...\n\n"
                logger.warning("Proceeding without MCP connection")
            else:
                logger.info(f"Connected to MCP server for query: {user_query}")
            
            # Create agent with or without MCP server based on connection
            mcp_servers = [self.mcp_server] if connection_successful else []
            
            agent = Agent(
                name="HVAR Local Guide Assistant",
                instructions=self.base_instructions,
                mcp_servers=mcp_servers,
                model=settings.OPENAI_MODEL
            )
            
            availability_note = "Real-time search tools are available." if connection_successful else "Real-time search tools are currently unavailable, but our local expertise is always ready to help."
            context_note = "Using previous conversation context." if context_messages else "No previous conversation context."
            
            task = f"""You are the virtual assistant for HVAR Local Guide.

{self.base_instructions}

{context_note}
{availability_note}

{enhanced_query}
"""
            
            think_buffer = ""
            showing_thought = False
            
            # Use asyncio.wait_for to set overall timeout
            try:
                result = Runner.run_streamed(agent, task)
                
                async for event in result.stream_events():
                    if event.type == "completion" and isinstance(event.data, ChatCompletionChunk):
                        if event.data.choices and event.data.choices[0].delta.content:
                            token = event.data.choices[0].delta.content
                            
                            if "<think>" in token:
                                showing_thought = True
                                think_buffer = ""
                                continue
                            elif "</think>" in token:
                                showing_thought = False
                                if think_buffer:
                                    yield f"🤔 *Planning your Hvar experience:* {think_buffer}\n"
                                continue
                            
                            if showing_thought:
                                think_buffer += token
                                if len(think_buffer) > 0:
                                    yield f"🤔 *Planning your Hvar experience:* {think_buffer}"
                            else:
                                if len(token) > 0:
                                    yield token
                                    
            except asyncio.TimeoutError:
                logger.error("Overall operation timed out")
                yield f"\n\n⚠️ *Timeout:* The search operation took too long, but don't worry! As your local experts on Hvar, we can still help you plan the perfect trip. {self.hvar_rag.get_booking_reminder()}"
                
        except Exception as e:
            logger.error(f"Error in get_itinerary_stream: {str(e)}")
            if "timeout" in str(e).lower() or "timed out" in str(e).lower():
                yield f"⚠️ *Timeout Error:* The travel search service is taking longer than expected. However, as local experts on Hvar, we're always ready to help plan your perfect Croatian adventure! {self.hvar_rag.get_booking_reminder()}"
            else:
                yield f"❌ *Error:* {str(e)}\n\nDon't worry though - our team at HVAR Local Guide is always here to help with personalized recommendations! {self.hvar_rag.get_booking_reminder()}"
        finally:
            if connection_successful:
                try:
                    await self.mcp_server.cleanup()
                    logger.info("MCP server connection cleaned up")
                except Exception as cleanup_error:
                    logger.error(f"Error during cleanup: {str(cleanup_error)}")

    async def get_itinerary(self, user_query: str, context_messages: Optional[List[Dict]] = None) -> str:
        """
        Generate travel itinerary with complete response and HVAR Local Guide RAG integration
        
        Args:
            user_query: User's travel planning query
            context_messages: Optional context messages from browser cache
            
        Returns:
            str: Complete response content
        """
        connection_successful = False
        
        try:
            # Enhance query with RAG information
            enhanced_query, rag_info = self._enhance_query_with_rag(user_query)
            
            # Build context-aware prompt if context is provided
            if context_messages:
                enhanced_query = self._build_context_prompt(enhanced_query, context_messages)
            
            # Try to connect with retry logic
            connection_successful = await self._connect_with_retry()
            
            if not connection_successful:
                logger.warning("Proceeding without MCP connection")
            else:
                logger.info(f"Connected to MCP server for query: {user_query}")
            
            # Create agent with or without MCP server based on connection
            mcp_servers = [self.mcp_server] if connection_successful else []
            
            agent = Agent(
                name="HVAR Local Guide Assistant",
                instructions=self.base_instructions,
                mcp_servers=mcp_servers,
                model=settings.OPENAI_MODEL
            )
            
            availability_note = "Real-time search tools are available." if connection_successful else "Real-time search tools are currently unavailable, but our local expertise is always ready to help."
            context_note = "Using previous conversation context." if context_messages else "No previous conversation context."
            
            task = f"""You are the virtual assistant for HVAR Local Guide.

{self.base_instructions}

{context_note}
{availability_note}

{enhanced_query}
"""
            
            # Set overall timeout for the operation
            try:
                result = await asyncio.wait_for(
                    Runner.run(agent, task),
                    timeout=120.0  # 2 minute overall timeout
                )
                
                # Extract the final_output from the result
                response_content = ""
                if hasattr(result, 'final_output') and result.final_output:
                    response_content = result.final_output
                else:
                    logger.warning(f"No final_output in result: {result}")
                    response_content = str(result)
                
                # Ensure HVAR Local Guide branding is included
                if "HVAR Local Guide" not in response_content and rag_info:
                    response_content += f"\n\n{self.hvar_rag.get_booking_reminder()}"
                
                return response_content
                    
            except asyncio.TimeoutError:
                logger.error("Overall operation timed out")
                timeout_message = f"""# Travel Planning with HVAR Local Guide - Service Update

🏝️ **Welcome to HVAR Local Guide!**

⚠️ **Service Notice:** Our travel search service is currently experiencing high demand and couldn't complete the search within the expected timeframe.

**Your Request:** {user_query}

**What we can do for you:**
As local experts on the beautiful island of Hvar, we're always ready to help you plan the perfect Croatian adventure!

{rag_info if rag_info else self.hvar_rag.search_relevant_info("general")}

**Next Steps:**
1. Contact us directly for immediate, personalized assistance
2. Try your search again in a few minutes
3. Break down your request (e.g., ask about specific services first)

{self.hvar_rag.get_booking_reminder()}

*This timeout is usually temporary and related to high service demand. Our personal service is always available!*"""
                
                return timeout_message
                
        except Exception as e:
            logger.error(f"Error in get_itinerary: {str(e)}")
            if "timeout" in str(e).lower() or "timed out" in str(e).lower():
                error_message = f"""# HVAR Local Guide - Service Timeout

🏝️ **Don't worry - we're still here to help!**

⚠️ **Service Timeout:** The automated search timed out for: "{user_query}"

**But here's what we can do:**
As your local experts on Hvar, we offer personalized service that goes beyond automated searches!

{rag_info if rag_info else self.hvar_rag.search_relevant_info("general")}

**Why choose our personal service:**
- Local expertise and insider knowledge
- Customized recommendations based on your preferences
- Direct booking assistance with best rates
- 24/7 support during your stay

{self.hvar_rag.get_booking_reminder()}

*Sometimes the best travel planning happens with a personal touch!*"""
                return error_message
            else:
                return f"""# HVAR Local Guide - Let's Plan Together!

🏝️ **Technical hiccup? No problem!**

While our automated system encountered an issue, our experienced team is always ready to help you discover the magic of Hvar!

{self.hvar_rag.search_relevant_info("general")}

**Error details:** {str(e)}

{self.hvar_rag.get_booking_reminder()}"""
        finally:
            if connection_successful:
                try:
                    await self.mcp_server.cleanup()
                    logger.info("MCP server connection cleaned up")
                except Exception as cleanup_error:
                    logger.error(f"Error during cleanup: {str(cleanup_error)}")

    def _build_context_prompt(self, user_query: str, context_messages: Optional[List[Dict]] = None) -> str:
        """Build context-aware prompt from chat history"""
        context_prompt = ""
        
        if context_messages and len(context_messages) > 0:
            context_prompt = "\n\n**CONVERSATION HISTORY:**\n"
            
            # Take only the most recent messages to avoid token limits
            recent_messages = context_messages[-10:] if len(context_messages) > 10 else context_messages
            
            for msg in recent_messages:
                role = msg.get("role", "unknown")
                content = msg.get("content", "")
                
                if role == "user":
                    context_prompt += f"User: {content}\n"
                elif role == "assistant":
                    # Truncate long assistant messages
                    truncated_content = content[:200] + "..." if len(content) > 200 else content
                    context_prompt += f"HVAR Local Guide Assistant: {truncated_content}\n"
            
            context_prompt += "\n**END OF CONVERSATION HISTORY**\n\n"
            logger.info(f"Using context from {len(recent_messages)} previous messages")
        
        full_prompt = f"{context_prompt}**CURRENT USER QUERY:** {user_query}"
        return full_prompt

    async def health_check(self) -> dict:
        """Check the health of the travel service and its dependencies"""
        health_status = {
            "service": "healthy",
            "hvar_rag": "healthy",
            "mcp_server": "unknown",
            "openai_client": "unknown",
            "timestamp": asyncio.get_event_loop().time()
        }
        
        # Check HVAR RAG system
        try:
            test_info = self.hvar_rag.search_relevant_info("test")
            health_status["hvar_rag"] = "healthy" if test_info else "unhealthy"
        except Exception as e:
            health_status["hvar_rag"] = f"unhealthy: {str(e)}"
        
        # Check MCP server connection
        try:
            connection_successful = await self._connect_with_retry(max_retries=1, delay=1.0)
            health_status["mcp_server"] = "healthy" if connection_successful else "unhealthy"
            if connection_successful:
                await self.mcp_server.cleanup()
        except Exception as e:
            health_status["mcp_server"] = f"unhealthy: {str(e)}"
        
        # Check OpenAI client (simple test)
        try:
            health_status["openai_client"] = "configured"
        except Exception as e:
            health_status["openai_client"] = f"error: {str(e)}"
        
        return health_status


# Global service instance
travel_service = TravelPlannerService()