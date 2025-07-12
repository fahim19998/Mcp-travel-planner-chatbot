# app/services/travel_service.py
import os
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
        self.mcp_server = MCPServerSse({"url": settings.MCP_SERVER_URL})
        self.openai_client = AsyncOpenAI(
            api_key=settings.OPENAI_API_KEY,
            base_url=settings.OPENAI_BASE_URL
        )
        
        self.instructions = """You are an expert travel planner.
Given a user query, resolve it, if needed you will use the connected MCP tool to assist with travel planning tasks. Your tasks include:

1. Search for flight options using the tools from the mcp server,
2. Search for hotel options using the tools from the mcp server, keeping in mind the user's preferences.
3. Once you've decided the best options based on the user query, for each flight and hotel, include the booking link, for hotels you may include thumbnail image links.
4. Estimate the total budget (flight + hotel for the stay).
5. Suggest a list of fun activities at the destination based on your knowledge about the destination.
6. Format the entire report in Markdown with clear headings and bullet points.

Any other suggestions which make the trip fun are also welcome."""

    async def get_itinerary_stream(self, user_query: str, history: list = None) -> AsyncGenerator[str, None]:
        """
        Generate travel itinerary with streaming response
        
        Args:
            user_query: User's travel planning query
            history: Optional conversation history
            
        Yields:
            str: Streaming response chunks
        """
        try:
            await self.mcp_server.connect()
            logger.info(f"Connected to MCP server for query: {user_query}")
            
            # Remove the openai_client parameter from Agent initialization
            agent = Agent(
                name="Travel Planner",
                instructions=self.instructions,
                mcp_servers=[self.mcp_server],
                model=settings.OPENAI_MODEL
            )
            
            task = f"You are a helpful travel planner assistant. Use the connected MCP tool to assist with travel planning tasks.\n\nUser Query: {user_query}\n\n"
            
            think_buffer = ""
            response_buffer = ""
            showing_thought = False
            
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
                                
        except Exception as e:
            logger.error(f"Error in get_itinerary_stream: {str(e)}")
            yield f"Error occurred: {str(e)}"
        finally:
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
        try:
            await self.mcp_server.connect()
            logger.info(f"Connected to MCP server for query: {user_query}")
            
            # Create agent
            agent = Agent(
                name="Travel Planner",
                instructions=self.instructions,
                mcp_servers=[self.mcp_server],
                model=settings.OPENAI_MODEL
            )
            
            task = f"You are a helpful travel planner assistant. Use the connected MCP tool to assist with travel planning tasks.\n\nUser Query: {user_query}\n\n"
            
            # Use Runner.run() for async context (FastAPI)
            result = await Runner.run(agent, task)
            
            # Extract the final_output from the result
            if hasattr(result, 'final_output') and result.final_output:
                return result.final_output
            else:
                logger.warning(f"No final_output in result: {result}")
                return str(result)
                
        except Exception as e:
            logger.error(f"Error in get_itinerary: {str(e)}")
            return f"Error occurred: {str(e)}"
        finally:
            try:
                await self.mcp_server.cleanup()
                logger.info("MCP server connection cleaned up")
            except Exception as cleanup_error:
                logger.error(f"Error during cleanup: {str(cleanup_error)}")


# Global service instance
travel_service = TravelPlannerService()