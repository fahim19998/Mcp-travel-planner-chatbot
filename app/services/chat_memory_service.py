# app/services/chat_memory_service.py
import os
import uuid
from typing import List, Dict, Optional, Any
from datetime import datetime, timedelta
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase, AsyncIOMotorCollection
from pymongo import IndexModel, ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.logging import logger


class ChatMessage(BaseModel):
    """Individual chat message model"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    role: str = Field(..., description="Message role: user, assistant, system")
    content: str = Field(..., description="Message content")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    metadata: Optional[Dict[str, Any]] = Field(None, description="Additional metadata")
    token_count: Optional[int] = Field(None, description="Token count for this message")


class ChatSession(BaseModel):
    """Chat session model"""
    session_id: str = Field(..., description="Unique session identifier")
    user_id: Optional[str] = Field(None, description="User identifier")
    title: Optional[str] = Field(None, description="Session title")
    messages: List[ChatMessage] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    last_activity: datetime = Field(default_factory=datetime.utcnow)
    total_messages: int = Field(0, description="Total message count")
    total_tokens: int = Field(0, description="Total tokens used")  # Changed from Optional[int] to int with default 0
    metadata: Optional[Dict[str, Any]] = Field(None, description="Session metadata")
    is_active: bool = Field(True, description="Whether session is active")


class ChatMemoryService:
    """MongoDB-based chat memory service"""
    
    def __init__(self):
        self.client: Optional[AsyncIOMotorClient] = None
        self.db: Optional[AsyncIOMotorDatabase] = None
        self.sessions_collection: Optional[AsyncIOMotorCollection] = None
        self.messages_collection: Optional[AsyncIOMotorCollection] = None
        self._connected = False
        
        # Configuration
        self.max_messages_per_session = getattr(settings, 'MAX_MESSAGES_PER_SESSION', 100)
        self.max_tokens_per_session = getattr(settings, 'MAX_TOKENS_PER_SESSION', 16000)
        self.session_ttl_days = getattr(settings, 'SESSION_TTL_DAYS', 30)
        self.cleanup_interval_hours = getattr(settings, 'CLEANUP_INTERVAL_HOURS', 24)
        
    async def connect(self):
        """Connect to MongoDB"""
        if self._connected:
            return
            
        try:
            # Get MongoDB URL from settings
            mongodb_url = getattr(settings, 'MONGODB_URL', 
                "mongodb+srv://fahimarefin83:17qkUEA4epjq3kvL@cluster0.pv1rlle.mongodb.net/tour_booking_db?retryWrites=true&w=majority&appName=Cluster0")
            
            self.client = AsyncIOMotorClient(mongodb_url)
            self.db = self.client.tour_booking_db
            self.sessions_collection = self.db.chat_sessions
            self.messages_collection = self.db.chat_messages
            
            # Create indexes for better performance
            await self._create_indexes()
            
            # Test connection
            await self.client.admin.command('ping')
            self._connected = True
            logger.info("Connected to MongoDB for chat memory service")
            
        except Exception as e:
            logger.error(f"Failed to connect to MongoDB: {str(e)}")
            raise
    
    async def disconnect(self):
        """Disconnect from MongoDB"""
        if self.client:
            self.client.close()
            self._connected = False
            logger.info("Disconnected from MongoDB")
    
    async def _create_indexes(self):
        """Create database indexes for optimal performance"""
        try:
            # Session indexes
            session_indexes = [
                IndexModel([("session_id", ASCENDING)], unique=True),
                IndexModel([("user_id", ASCENDING)]),
                IndexModel([("created_at", DESCENDING)]),
                IndexModel([("last_activity", DESCENDING)]),
                IndexModel([("is_active", ASCENDING)]),
                IndexModel([("created_at", ASCENDING)], expireAfterSeconds=self.session_ttl_days * 24 * 3600)
            ]
            await self.sessions_collection.create_indexes(session_indexes)
            
            # Message indexes
            message_indexes = [
                IndexModel([("session_id", ASCENDING), ("timestamp", ASCENDING)]),
                IndexModel([("session_id", ASCENDING), ("role", ASCENDING)]),
                IndexModel([("timestamp", DESCENDING)]),
                IndexModel([("timestamp", ASCENDING)], expireAfterSeconds=self.session_ttl_days * 24 * 3600)
            ]
            await self.messages_collection.create_indexes(message_indexes)
            
            logger.info("Created database indexes for chat memory service")
            
        except Exception as e:
            logger.error(f"Error creating indexes: {str(e)}")
    
    async def create_session(self, user_id: Optional[str] = None, title: Optional[str] = None, 
                           metadata: Optional[Dict[str, Any]] = None) -> str:
        """Create a new chat session"""
        await self.connect()
        
        session_id = str(uuid.uuid4())
        session = ChatSession(
            session_id=session_id,
            user_id=user_id,
            title=title or f"Travel Chat - {datetime.utcnow().strftime('%Y-%m-%d %H:%M')}",
            metadata=metadata or {}
        )
        
        try:
            await self.sessions_collection.insert_one(session.dict())
            logger.info(f"Created new chat session: {session_id}")
            return session_id
            
        except DuplicateKeyError:
            logger.warning(f"Session ID collision, generating new one: {session_id}")
            return await self.create_session(user_id, title, metadata)
        except Exception as e:
            logger.error(f"Error creating session: {str(e)}")
            raise
    
    async def add_message(self, session_id: str, role: str, content: str, 
                     metadata: Optional[Dict[str, Any]] = None, 
                     token_count: Optional[int] = None) -> str:
        """Add a message to a chat session"""
        await self.connect()
        
        message = ChatMessage(
            role=role,
            content=content,
            metadata=metadata or {},
            token_count=token_count
        )
        
        try:
            # Insert message
            await self.messages_collection.insert_one({
                **message.dict(),
                "session_id": session_id
            })
            
            # First, ensure total_tokens is initialized to 0 if it's null
            await self.sessions_collection.update_one(
                {
                    "session_id": session_id,
                    "$or": [
                        {"total_tokens": {"$exists": False}},
                        {"total_tokens": None}
                    ]
                },
                {"$set": {"total_tokens": 0}}
            )
            
            # Now safely update session metadata with both $set and $inc
            update_operations = {
                "$set": {
                    "updated_at": datetime.utcnow(),
                    "last_activity": datetime.utcnow()
                },
                "$inc": {
                    "total_messages": 1,
                    "total_tokens": token_count or 0
                }
            }
            
            await self.sessions_collection.update_one(
                {"session_id": session_id},
                update_operations
            )
            
            # Check if we need to trim old messages
            await self._trim_session_if_needed(session_id)
            
            logger.info(f"Added message to session {session_id}: {role}")
            return message.id
            
        except Exception as e:
            logger.error(f"Error adding message: {str(e)}")
            raise
    
    async def get_session_messages(self, session_id: str, limit: Optional[int] = None, 
                                  offset: int = 0) -> List[Dict[str, Any]]:
        """Get messages from a chat session"""
        await self.connect()
        
        try:
            query = {"session_id": session_id}
            cursor = self.messages_collection.find(query).sort("timestamp", ASCENDING)
            
            if offset > 0:
                cursor = cursor.skip(offset)
            if limit:
                cursor = cursor.limit(limit)
            
            messages = []
            async for message in cursor:
                # Remove MongoDB-specific fields
                message.pop("_id", None)
                message.pop("session_id", None)
                messages.append(message)
            
            logger.info(f"Retrieved {len(messages)} messages for session {session_id}")
            return messages
            
        except Exception as e:
            logger.error(f"Error retrieving messages: {str(e)}")
            raise
    
    async def get_recent_messages(self, session_id: str, count: int = 10) -> List[Dict[str, Any]]:
        """Get recent messages from a session (most recent first)"""
        await self.connect()
        
        try:
            query = {"session_id": session_id}
            cursor = self.messages_collection.find(query).sort("timestamp", DESCENDING).limit(count)
            
            messages = []
            async for message in cursor:
                message.pop("_id", None)
                message.pop("session_id", None)
                messages.append(message)
            
            # Reverse to get chronological order
            messages.reverse()
            
            logger.info(f"Retrieved {len(messages)} recent messages for session {session_id}")
            return messages
            
        except Exception as e:
            logger.error(f"Error retrieving recent messages: {str(e)}")
            raise
    
    async def get_session_context(self, session_id: str, max_tokens: Optional[int] = None) -> Dict[str, Any]:
        """Get session context with smart truncation based on token limits"""
        await self.connect()
        
        try:
            # Get session info
            session = await self.sessions_collection.find_one({"session_id": session_id})
            if not session:
                raise ValueError(f"Session not found: {session_id}")
            
            # Get recent messages
            max_context_tokens = max_tokens or self.max_tokens_per_session
            messages = await self.get_recent_messages(session_id, count=50)  # Start with recent 50
            
            # Smart truncation based on estimated tokens
            context_messages = []
            estimated_tokens = 0
            
            for message in reversed(messages):  # Start from most recent
                # Rough token estimation (4 chars per token)
                message_tokens = len(message.get("content", "")) // 4
                
                if estimated_tokens + message_tokens > max_context_tokens and context_messages:
                    break
                
                context_messages.insert(0, message)  # Insert at beginning
                estimated_tokens += message_tokens
            
            return {
                "session_id": session_id,
                "user_id": session.get("user_id"),
                "title": session.get("title"),
                "messages": context_messages,
                "total_messages": session.get("total_messages", 0),
                "estimated_tokens": estimated_tokens,
                "created_at": session.get("created_at"),
                "last_activity": session.get("last_activity")
            }
            
        except Exception as e:
            logger.error(f"Error getting session context: {str(e)}")
            raise
    
    async def get_user_sessions(self, user_id: str, limit: int = 20, offset: int = 0) -> List[Dict[str, Any]]:
        """Get all sessions for a user"""
        await self.connect()
        
        try:
            query = {"user_id": user_id, "is_active": True}
            cursor = self.sessions_collection.find(
                query,
                {"session_id": 1, "title": 1, "created_at": 1, "last_activity": 1, "total_messages": 1}
            ).sort("last_activity", DESCENDING).skip(offset).limit(limit)
            
            sessions = []
            async for session in cursor:
                session.pop("_id", None)
                sessions.append(session)
            
            logger.info(f"Retrieved {len(sessions)} sessions for user {user_id}")
            return sessions
            
        except Exception as e:
            logger.error(f"Error retrieving user sessions: {str(e)}")
            raise
    
    async def update_session_title(self, session_id: str, title: str) -> bool:
        """Update session title"""
        await self.connect()
        
        try:
            result = await self.sessions_collection.update_one(
                {"session_id": session_id},
                {"$set": {"title": title, "updated_at": datetime.utcnow()}}
            )
            
            success = result.modified_count > 0
            if success:
                logger.info(f"Updated title for session {session_id}")
            return success
            
        except Exception as e:
            logger.error(f"Error updating session title: {str(e)}")
            raise
    
    async def delete_session(self, session_id: str) -> bool:
        """Delete a chat session and all its messages"""
        await self.connect()
        
        try:
            # Delete messages first
            await self.messages_collection.delete_many({"session_id": session_id})
            
            # Delete session
            result = await self.sessions_collection.delete_one({"session_id": session_id})
            
            success = result.deleted_count > 0
            if success:
                logger.info(f"Deleted session {session_id}")
            return success
            
        except Exception as e:
            logger.error(f"Error deleting session: {str(e)}")
            raise
    
    async def archive_session(self, session_id: str) -> bool:
        """Archive a session (mark as inactive)"""
        await self.connect()
        
        try:
            result = await self.sessions_collection.update_one(
                {"session_id": session_id},
                {"$set": {"is_active": False, "updated_at": datetime.utcnow()}}
            )
            
            success = result.modified_count > 0
            if success:
                logger.info(f"Archived session {session_id}")
            return success
            
        except Exception as e:
            logger.error(f"Error archiving session: {str(e)}")
            raise
    
    async def _trim_session_if_needed(self, session_id: str):
        """Trim old messages if session exceeds limits"""
        try:
            # Count messages in session
            message_count = await self.messages_collection.count_documents({"session_id": session_id})
            
            if message_count > self.max_messages_per_session:
                # Keep only the most recent messages
                excess_count = message_count - self.max_messages_per_session
                
                # Find the oldest messages to delete
                oldest_messages = await self.messages_collection.find(
                    {"session_id": session_id}
                ).sort("timestamp", ASCENDING).limit(excess_count).to_list(length=excess_count)
                
                if oldest_messages:
                    message_ids = [msg["id"] for msg in oldest_messages]
                    await self.messages_collection.delete_many({"id": {"$in": message_ids}})
                    logger.info(f"Trimmed {len(message_ids)} old messages from session {session_id}")
                    
        except Exception as e:
            logger.error(f"Error trimming session: {str(e)}")
    
    async def cleanup_old_sessions(self):
        """Clean up old inactive sessions"""
        await self.connect()
        
        try:
            cutoff_date = datetime.utcnow() - timedelta(days=self.session_ttl_days)
            
            # Delete old sessions
            sessions_result = await self.sessions_collection.delete_many({
                "last_activity": {"$lt": cutoff_date},
                "is_active": False
            })
            
            # Delete old messages
            messages_result = await self.messages_collection.delete_many({
                "timestamp": {"$lt": cutoff_date}
            })
            
            logger.info(f"Cleaned up {sessions_result.deleted_count} old sessions and {messages_result.deleted_count} old messages")
            
        except Exception as e:
            logger.error(f"Error during cleanup: {str(e)}")
    
    async def get_stats(self) -> Dict[str, Any]:
        """Get service statistics"""
        await self.connect()
        
        try:
            total_sessions = await self.sessions_collection.count_documents({})
            active_sessions = await self.sessions_collection.count_documents({"is_active": True})
            total_messages = await self.messages_collection.count_documents({})
            
            # Recent activity (last 24 hours)
            recent_cutoff = datetime.utcnow() - timedelta(hours=24)
            recent_sessions = await self.sessions_collection.count_documents({
                "last_activity": {"$gte": recent_cutoff}
            })
            
            return {
                "total_sessions": total_sessions,
                "active_sessions": active_sessions,
                "total_messages": total_messages,
                "recent_active_sessions": recent_sessions,
                "connected": self._connected,
                "timestamp": datetime.utcnow()
            }
            
        except Exception as e:
            logger.error(f"Error getting stats: {str(e)}")
            raise


# Global service instance
chat_memory_service = ChatMemoryService()