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
from app.services.chat_memory_service import chat_memory_service


class TravelPlannerService:
    """Service for travel planning using MCP agents with chat memory"""
    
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
        
        self.base_instructions = """You are an expert travel planner with access to conversation history.
Given a user query and conversation context, resolve it, if needed you will use the connected MCP tool to assist with travel planning tasks. Your tasks include:

1. **Context Awareness**: Review the conversation history to understand the user's preferences, previous requests, and ongoing travel plans.
2. **Search for flight options** using the tools from the mcp server, considering previously mentioned preferences.
3. **Search for hotel options** using the tools from the mcp server, keeping in mind the user's stated preferences and budget.
4. **Reference previous conversations**: If the user refers to "the trip we discussed" or similar, use the conversation history to understand what they mean.
5. **Maintain continuity**: Build upon previous suggestions and remember user feedback.
6. **Provide booking links**: For each flight and hotel recommendation, include booking links and thumbnail images where available.
7. **Budget tracking**: Estimate total budget and compare with any previously mentioned budget constraints.
8. **Activity suggestions**: Suggest activities based on the destination and any previously expressed interests.
9. **Format in Markdown**: Present everything in clear, organized Markdown format.

**Important Instructions:**
- If this is a continuation of a previous conversation, acknowledge what was previously discussed
- If user preferences or constraints were mentioned before, respect and reference them
- If any tool call fails due to timeout or connection issues, continue with available information
- Be conversational and reference the chat history naturally
- If the user asks about "my trip" or "the hotel I mentioned," refer to the conversation history"""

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

    async def _build_context_prompt(self, user_query: str, session_id: Optional[str] = None, 
                                  max_context_messages: int = 10) -> tuple[str, bool]:
        """Build context-aware prompt from chat history"""
        context_used = False
        context_prompt = ""
        
        if session_id:
            try:
                # Get session context
                session_context = await chat_memory_service.get_session_context(
                    session_id, max_tokens=4000
                )
                
                if session_context and session_context.get("messages"):
                    messages = session_context["messages"][-max_context_messages:]  # Get recent messages
                    
                    if messages:
                        context_used = True
                        context_prompt = "\n\n**CONVERSATION HISTORY:**\n"
                        
                        for msg in messages:
                            role = msg.get("role", "unknown")
                            content = msg.get("content", "")
                            timestamp = msg.get("timestamp", "")
                            
                            if role == "user":
                                context_prompt += f"User: {content}\n"
                            elif role == "assistant":
                                context_prompt += f"Assistant: {content}\n"
                        
                        context_prompt += "\n**END OF CONVERSATION HISTORY**\n\n"
                        
                        logger.info(f"Using context from {len(messages)} previous messages")
                    
            except Exception as e:
                logger.error(f"Error building context prompt: {str(e)}")
                # Continue without context if there's an error
        
        full_prompt = f"{context_prompt}**CURRENT USER QUERY:** {user_query}"
        return full_prompt, context_used

    async def _save_message_to_memory(self, session_id: str, role: str, content: str, 
                                    metadata: Optional[Dict[str, Any]] = None):
        """Save message to chat memory"""
        try:
            await chat_memory_service.add_message(
                session_id=session_id,
                role=role,
                content=content,
                metadata=metadata
            )
        except Exception as e:
            logger.error(f"Error saving message to memory: {str(e)}")
            # Don't raise the error - continue even if memory save fails

    async def get_itinerary_stream(self, user_query: str, session_id: Optional[str] = None,
                                 user_id: Optional[str] = None, use_memory: bool = True,
                                 max_context_messages: int = 10) -> AsyncGenerator[str, None]:
        """
        Generate travel itinerary with streaming response and chat memory
        
        Args:
            user_query: User's travel planning query
            session_id: Optional chat session ID
            user_id: Optional user ID
            use_memory: Whether to use chat memory
            max_context_messages: Maximum context messages to use
            
        Yields:
            str: Streaming response chunks
        """
        connection_successful = False
        context_used = False
        
        try:
            # Create new session if needed
            if use_memory and not session_id:
                session_id = await chat_memory_service.create_session(
                    user_id=user_id,
                    title=f"Travel Chat - {user_query[:50]}..."
                )
                logger.info(f"Created new session: {session_id}")
            
            # Save user message to memory
            if use_memory and session_id:
                await self._save_message_to_memory(session_id, "user", user_query)
            
            # Build context-aware prompt
            if use_memory and session_id:
                enhanced_query, context_used = await self._build_context_prompt(
                    user_query, session_id, max_context_messages
                )
            else:
                enhanced_query = user_query
            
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
            
            context_note = "Using conversation history for context." if context_used else "No previous conversation context."
            availability_note = "Real-time search tools are available." if connection_successful else "Real-time search tools are currently unavailable."
            
            task = f"""You are a helpful travel planner assistant. 
{self.base_instructions}

{context_note}
{availability_note}

{enhanced_query}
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
                
                # Save assistant response to memory
                if use_memory and session_id and response_buffer:
                    await self._save_message_to_memory(
                        session_id, "assistant", response_buffer,
                        metadata={"context_used": context_used, "connection_successful": connection_successful}
                    )
                                    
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

    async def get_itinerary(self, user_query: str, session_id: Optional[str] = None,
                          user_id: Optional[str] = None, use_memory: bool = True,
                          max_context_messages: int = 10) -> tuple[str, str, bool]:
        """
        Generate travel itinerary with complete response and chat memory
        
        Args:
            user_query: User's travel planning query
            session_id: Optional chat session ID
            user_id: Optional user ID
            use_memory: Whether to use chat memory
            max_context_messages: Maximum context messages to use
            
        Returns:
            tuple: (response_content, session_id, context_used)
        """
        connection_successful = False
        context_used = False
        
        try:
            # Create new session if needed
            if use_memory and not session_id:
                session_id = await chat_memory_service.create_session(
                    user_id=user_id,
                    title=f"Travel Chat - {user_query[:50]}..."
                )
                logger.info(f"Created new session: {session_id}")
            
            # Save user message to memory
            if use_memory and session_id:
                await self._save_message_to_memory(session_id, "user", user_query)
            
            # Build context-aware prompt
            if use_memory and session_id:
                enhanced_query, context_used = await self._build_context_prompt(
                    user_query, session_id, max_context_messages
                )
            else:
                enhanced_query = user_query
            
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
            
            context_note = "Using conversation history for context." if context_used else "No previous conversation context."
            availability_note = "Real-time search tools are available." if connection_successful else "Real-time search tools are currently unavailable."
            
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
                
                # Save assistant response to memory
                if use_memory and session_id and response_content:
                    await self._save_message_to_memory(
                        session_id, "assistant", response_content,
                        metadata={"context_used": context_used, "connection_successful": connection_successful}
                    )
                
                return response_content, session_id, context_used
                    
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
                
                return timeout_message, session_id, context_used
                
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
                return error_message, session_id, context_used
            else:
                return f"Error occurred: {str(e)}", session_id, context_used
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
            "chat_memory": "unknown",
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
        
        # Check chat memory service
        try:
            memory_stats = await chat_memory_service.get_stats()
            health_status["chat_memory"] = "healthy" if memory_stats.get("connected") else "unhealthy"
            health_status["memory_stats"] = memory_stats
        except Exception as e:
            health_status["chat_memory"] = f"unhealthy: {str(e)}"
        
        return health_status


# Global service instance
travel_service = TravelPlannerService()