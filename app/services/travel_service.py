# app/services/travel_service.py
import os
import asyncio
from typing import AsyncGenerator
from openai.types.chat import ChatCompletionChunk
from agents import Agent, Runner
from openai import AsyncOpenAI
from agents.mcp.server import MCPServerSse

from app.core.config import settings
from app.core.logging import logger


class TravelPlannerService:
    """Service for travel planning using MCP agents"""
    
    def __init__(self):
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
        
        self.instructions = """You are an expert travel planner.
Given a user query, resolve it, if needed you will use the connected MCP tool to assist with travel planning tasks. Your tasks include:

1. Search for flight options using the tools from the mcp server,
2. Search for hotel options using the tools from the mcp server, keeping in mind the user's preferences.
3. Once you've decided the best options based on the user query, for each flight and hotel, include the booking link, for hotels you may include thumbnail image links.
4. Estimate the total budget (flight + hotel for the stay).
5. Suggest a list of fun activities at the destination based on your knowledge about the destination.
6. Format the entire report in Markdown with clear headings and bullet points.

Any other suggestions which make the trip fun are also welcome.

Important: If any tool call fails due to timeout or connection issues, continue with the available information and mention the limitation in your response."""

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

    async def get_itinerary_stream(self, user_query: str, history: list = None) -> AsyncGenerator[str, None]:
        """
        Generate travel itinerary with streaming response
        
        Args:
            user_query: User's travel planning query
            history: Optional conversation history
            
        Yields:
            str: Streaming response chunks
        """
        connection_successful = False
        
        try:
            # Try to connect with retry logic
            connection_successful = await self._connect_with_retry()
            
            if not connection_successful:
                yield "⚠️ *Connection Issue:* Unable to connect to travel search service. Proceeding with general recommendations...\n\n"
                logger.warning("Proceeding without MCP connection")
            else:
                logger.info(f"Connected to MCP server for query: {user_query}")
            
            # Create agent with or without MCP server based on connection
            mcp_servers = [self.mcp_server] if connection_successful else []
            
            agent = Agent(
                name="Travel Planner",
                instructions=self.instructions,
                mcp_servers=mcp_servers,
                model=settings.OPENAI_MODEL
            )
            
            task = f"""You are a helpful travel planner assistant. 
{'Use the connected MCP tool to assist with travel planning tasks.' if connection_successful else 'Provide general travel recommendations based on your knowledge.'}

User Query: {user_query}

{'Note: Real-time search tools are available for flights and hotels.' if connection_successful else 'Note: Real-time search tools are currently unavailable, but I can provide general guidance and recommendations.'}
"""
            
            think_buffer = ""
            response_buffer = ""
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
                                    yield f"🤔 *Thinking:* {think_buffer}\n"
                                continue
                            
                            if showing_thought:
                                think_buffer += token
                                if len(think_buffer) > 0:
                                    yield f"🤔 *Thinking:* {think_buffer}"
                            else:
                                response_buffer += token
                                if len(response_buffer) > 0:
                                    yield token
                                    
            except asyncio.TimeoutError:
                logger.error("Overall operation timed out")
                yield "\n\n⚠️ *Timeout:* The search operation took too long. Here's what I could gather..."
                
        except Exception as e:
            logger.error(f"Error in get_itinerary_stream: {str(e)}")
            if "timeout" in str(e).lower() or "timed out" in str(e).lower():
                yield f"⚠️ *Timeout Error:* The travel search service is taking longer than expected. This might be due to high demand or network issues. Please try again in a few moments."
            else:
                yield f"❌ *Error:* {str(e)}"
        finally:
            if connection_successful:
                try:
                    await self.mcp_server.cleanup()
                    logger.info("MCP server connection cleaned up")
                except Exception as cleanup_error:
                    logger.error(f"Error during cleanup: {str(cleanup_error)}")

    async def get_itinerary(self, user_query: str, history: list = None) -> str:
        """
        Generate travel itinerary with complete response
        
        Args:
            user_query: User's travel planning query
            history: Optional conversation history
            
        Returns:
            str: Complete travel itinerary
        """
        connection_successful = False
        
        try:
            # Try to connect with retry logic
            connection_successful = await self._connect_with_retry()
            
            if not connection_successful:
                logger.warning("Proceeding without MCP connection")
            else:
                logger.info(f"Connected to MCP server for query: {user_query}")
            
            # Create agent with or without MCP server based on connection
            mcp_servers = [self.mcp_server] if connection_successful else []
            
            agent = Agent(
                name="Travel Planner",
                instructions=self.instructions,
                mcp_servers=mcp_servers,
                model=settings.OPENAI_MODEL
            )
            
            task = f"""You are a helpful travel planner assistant. 
{'Use the connected MCP tool to assist with travel planning tasks.' if connection_successful else 'Provide general travel recommendations based on your knowledge.'}

User Query: {user_query}

{'Note: Real-time search tools are available for flights and hotels.' if connection_successful else 'Note: Real-time search tools are currently unavailable, but I can provide general guidance and recommendations.'}
"""
            
            # Set overall timeout for the operation
            try:
                result = await asyncio.wait_for(
                    Runner.run(agent, task),
                    timeout=120.0  # 2 minute overall timeout
                )
                
                # Extract the final_output from the result
                if hasattr(result, 'final_output') and result.final_output:
                    return result.final_output
                else:
                    logger.warning(f"No final_output in result: {result}")
                    return str(result)
                    
            except asyncio.TimeoutError:
                logger.error("Overall operation timed out")
                return f"""# Travel Planning Request - Timeout

⚠️ **Service Timeout Notice**

The travel search service is currently experiencing high demand and couldn't complete the search within the expected timeframe. 

**Your Request:** {user_query}

**What you can do:**
1. Try again in a few minutes when the service load is lower
2. Break down your request into smaller parts (e.g., search for flights first, then hotels)
3. Contact support if the issue persists

**General Recommendations:**
While we couldn't fetch real-time data, I recommend checking major travel booking sites like:
- Expedia, Booking.com, or Kayak for hotels
- Google Flights, Expedia, or airline websites for flights

This timeout is usually temporary and related to high service demand or network connectivity issues."""
                
        except Exception as e:
            logger.error(f"Error in get_itinerary: {str(e)}")
            if "timeout" in str(e).lower() or "timed out" in str(e).lower():
                return f"""# Travel Planning Error - Timeout

⚠️ **Service Timeout**

The travel search service timed out while processing your request: "{user_query}"

**This usually happens due to:**
- High demand on travel search services
- Network connectivity issues
- External API limitations

**Please try again in a few minutes.** If the problem persists, consider:
1. Simplifying your search criteria
2. Searching for one component at a time (flights vs hotels)
3. Checking travel sites directly as an alternative

We apologize for the inconvenience and appreciate your patience."""
            else:
                return f"Error occurred: {str(e)}"
        finally:
            if connection_successful:
                try:
                    await self.mcp_server.cleanup()
                    logger.info("MCP server connection cleaned up")
                except Exception as cleanup_error:
                    logger.error(f"Error during cleanup: {str(cleanup_error)}")

    async def health_check(self) -> dict:
        """Check the health of the travel service and its dependencies"""
        health_status = {
            "service": "healthy",
            "mcp_server": "unknown",
            "openai_client": "unknown",
            "timestamp": asyncio.get_event_loop().time()
        }
        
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
            # This is a minimal test - you might want to make it more comprehensive
            health_status["openai_client"] = "configured"
        except Exception as e:
            health_status["openai_client"] = f"error: {str(e)}"
        
        return health_status


# Global service instance
travel_service = TravelPlannerService()