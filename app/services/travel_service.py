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


class TravelPlannerService:
    """Service for travel planning using MCP agents without database dependency"""
    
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
        
        self.base_instructions = """You are an expert travel planner assistant.
Given a user query, provide comprehensive travel planning assistance. Your tasks include:

1. **Search for flight options** using the tools from the mcp server when available
2. **Search for hotel options** using the tools from the mcp server when available
3. **Provide booking links**: For each flight and hotel recommendation, include booking links and thumbnail images where available
4. **Budget estimation**: Provide rough budget estimates for the suggested options
5. **Activity suggestions**: Suggest popular activities and attractions based on the destination
6. **Travel tips**: Include relevant travel tips, best times to visit, and local information
7. **Format in Markdown**: Present everything in clear, organized Markdown format

**Important Instructions:**
- If any tool call fails due to timeout or connection issues, continue with general recommendations
- Be helpful and provide useful travel advice even when real-time search tools are unavailable
- Include practical information like visa requirements, weather, and local customs when relevant
- Format responses in a clear, structured manner with headers and bullet points
"""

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
        Generate travel itinerary with streaming response
        
        Args:
            user_query: User's travel planning query
            context_messages: Optional context messages from browser cache
            
        Yields:
            str: Streaming response chunks
        """
        connection_successful = False
        
        try:
            # Build context-aware prompt if context is provided
            enhanced_query = self._build_context_prompt(user_query, context_messages)
            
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
                instructions=self.base_instructions,
                mcp_servers=mcp_servers,
                model=settings.OPENAI_MODEL
            )
            
            availability_note = "Real-time search tools are available." if connection_successful else "Real-time search tools are currently unavailable."
            context_note = "Using previous conversation context." if context_messages else "No previous conversation context."
            
            task = f"""You are a helpful travel planner assistant. 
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
                                    yield f"🤔 *Thinking:* {think_buffer}\n"
                                continue
                            
                            if showing_thought:
                                think_buffer += token
                                if len(think_buffer) > 0:
                                    yield f"🤔 *Thinking:* {think_buffer}"
                            else:
                                if len(token) > 0:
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

    async def get_itinerary(self, user_query: str, context_messages: Optional[List[Dict]] = None) -> str:
        """
        Generate travel itinerary with complete response
        
        Args:
            user_query: User's travel planning query
            context_messages: Optional context messages from browser cache
            
        Returns:
            str: Complete response content
        """
        connection_successful = False
        
        try:
            # Build context-aware prompt if context is provided
            enhanced_query = self._build_context_prompt(user_query, context_messages)
            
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
                instructions=self.base_instructions,
                mcp_servers=mcp_servers,
                model=settings.OPENAI_MODEL
            )
            
            availability_note = "Real-time search tools are available." if connection_successful else "Real-time search tools are currently unavailable."
            context_note = "Using previous conversation context." if context_messages else "No previous conversation context."
            
            task = f"""You are a helpful travel planner assistant. 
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
                
                return response_content
                    
            except asyncio.TimeoutError:
                logger.error("Overall operation timed out")
                timeout_message = f"""# Travel Planning Request - Timeout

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
                
                return timeout_message
                
        except Exception as e:
            logger.error(f"Error in get_itinerary: {str(e)}")
            if "timeout" in str(e).lower() or "timed out" in str(e).lower():
                error_message = f"""# Travel Planning Error - Timeout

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
                return error_message
            else:
                return f"Error occurred: {str(e)}"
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
                    context_prompt += f"Assistant: {truncated_content}\n"
            
            context_prompt += "\n**END OF CONVERSATION HISTORY**\n\n"
            logger.info(f"Using context from {len(recent_messages)} previous messages")
        
        full_prompt = f"{context_prompt}**CURRENT USER QUERY:** {user_query}"
        return full_prompt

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
            health_status["openai_client"] = "configured"
        except Exception as e:
            health_status["openai_client"] = f"error: {str(e)}"
        
        return health_status


# Global service instance
travel_service = TravelPlannerService()