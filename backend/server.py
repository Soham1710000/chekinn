from fastapi import FastAPI, APIRouter, File, UploadFile, HTTPException, Form, Request
from fastapi.responses import StreamingResponse, Response, HTMLResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime
from bson import ObjectId
import io

# Import services
from services.gemini_service import GeminiService
from services.whisper_service import WhisperService
from services.tts_service import TTSService
from services.learning_service import LearningService
from services.matching_service import MatchingService
from services.moderation_service import ModerationService
from services.fireflies_service import FirefliesService
from services.profile_builder_service import ProfileBuilderService

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Initialize services
gemini_service = GeminiService()
whisper_service = WhisperService()
tts_service = TTSService()
learning_service = LearningService(db)
matching_service = MatchingService(db, gemini_service)
moderation_service = ModerationService()
fireflies_service = FirefliesService(db)
profile_builder_service = ProfileBuilderService(db)

# Setup templates
templates = Jinja2Templates(directory=str(ROOT_DIR / "templates"))

# Create the main app
app = FastAPI()
api_router = APIRouter(prefix="/api")

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ============================================================================
# MODELS
# ============================================================================

class PyObjectId(ObjectId):
    @classmethod
    def __get_validators__(cls):
        yield cls.validate

    @classmethod
    def validate(cls, v):
        if not ObjectId.is_valid(v):
            raise ValueError("Invalid ObjectId")
        return ObjectId(v)

    @classmethod
    def __get_pydantic_json_schema__(cls, field_schema):
        field_schema.update(type="string")

class UserCreate(BaseModel):
    name: str
    city: Optional[str] = None
    current_role: Optional[str] = None
    industries: Optional[List[str]] = []
    intent: Optional[str] = None
    open_to_intros: bool = True
    preferred_mode: str = "voice"

class UserResponse(BaseModel):
    id: str
    name: str
    city: Optional[str] = None
    current_role: Optional[str] = None
    industries: Optional[List[str]] = []
    intent: Optional[str] = None
    open_to_intros: bool
    preferred_mode: str
    created_at: datetime

class MessageCreate(BaseModel):
    user_id: str
    text: str
    is_voice: bool = False
    audio_duration: Optional[float] = None

class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: str  # "user" or "assistant"
    text: str
    track: Optional[str] = None
    is_voice: bool
    audio_duration: Optional[float] = None
    has_audio_response: bool = False
    created_at: datetime

class ConversationResponse(BaseModel):
    id: str
    user_id: str
    current_track: Optional[str] = None
    message_count: int
    created_at: datetime
    updated_at: datetime

class IntroResponse(BaseModel):
    id: str
    from_user_id: str
    to_user_id: str
    status: str  # "pending", "accepted", "declined"
    reason: str
    created_at: datetime

class IntroActionRequest(BaseModel):
    intro_id: str
    action: str  # "accept" or "decline"

class AnalyticsResponse(BaseModel):
    total_users: int
    active_users: int
    total_conversations: int
    total_messages: int
    total_voice_messages: int
    track_distribution: Dict[str, int]
    intros_suggested: int
    intros_accepted: int
    intros_declined: int
    power_users: int

class TrackSelectorRequest(BaseModel):
    user_id: str
    track: str  # "cat_mba" or "jobs_career"

# ============================================================================
# USER ROUTES
# ============================================================================

@api_router.post("/users", response_model=UserResponse)
async def create_user(user: UserCreate):
    """Create a new user"""
    user_dict = user.dict()
    user_dict["created_at"] = datetime.utcnow()
    user_dict["updated_at"] = datetime.utcnow()
    
    result = await db.users.insert_one(user_dict)
    
    # Create initial conversation
    conversation = {
        "user_id": str(result.inserted_id),
        "current_track": None,
        "message_count": 0,
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow()
    }
    await db.conversations.insert_one(conversation)
    
    return UserResponse(
        id=str(result.inserted_id),
        created_at=user_dict["created_at"],
        **user.dict()
    )

@api_router.get("/users/{user_id}", response_model=UserResponse)
async def get_user(user_id: str):
    """Get user by ID"""
    user = await db.users.find_one({"_id": ObjectId(user_id)})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    return UserResponse(
        id=str(user["_id"]),
        name=user["name"],
        city=user.get("city"),
        current_role=user.get("current_role"),
        industries=user.get("industries", []),
        intent=user.get("intent"),
        open_to_intros=user.get("open_to_intros", True),
        preferred_mode=user.get("preferred_mode", "voice"),
        created_at=user["created_at"]
    )

# ============================================================================
# CHAT ROUTES
# ============================================================================

@api_router.post("/chat/message", response_model=MessageResponse)
async def send_message(message: MessageCreate):
    """Send a message and get AI response"""
    try:
        # Get or create conversation
        conversation = await db.conversations.find_one({"user_id": message.user_id})
        if not conversation:
            conversation = {
                "user_id": message.user_id,
                "current_track": None,
                "message_count": 0,
                "created_at": datetime.utcnow(),
                "updated_at": datetime.utcnow()
            }
            conv_result = await db.conversations.insert_one(conversation)
            conversation["_id"] = conv_result.inserted_id
        
        # Get user info and learnings
        user = await db.users.find_one({"_id": ObjectId(message.user_id)})
        learnings = await db.learnings.find_one({"user_id": message.user_id})
        
        # Get conversation history
        messages = await db.messages.find(
            {"conversation_id": str(conversation["_id"])}
        ).sort("created_at", -1).limit(20).to_list(20)
        messages.reverse()
        
        # Build conversation history for AI
        conversation_history = []
        for msg in messages:
            conversation_history.append({
                "role": msg["role"],
                "text": msg["text"]
            })
        
        # Save user message
        user_message = {
            "conversation_id": str(conversation["_id"]),
            "role": "user",
            "text": message.text,
            "is_voice": message.is_voice,
            "audio_duration": message.audio_duration,
            "has_audio_response": False,
            "created_at": datetime.utcnow()
        }
        user_msg_result = await db.messages.insert_one(user_message)
        
        # Generate AI response
        ai_response = await gemini_service.generate_response(
            user_message=message.text,
            conversation_history=conversation_history,
            user_context={
                "name": user.get("name", "there"),
                "intent": user.get("intent"),
                "current_track": conversation.get("current_track"),
                "message_count": conversation.get("message_count", 0)
            },
            learnings=learnings.get("data") if learnings else None
        )
        
        # Detect track
        track = await gemini_service.detect_track(message.text, conversation_history)
        
        # Save assistant message
        assistant_message = {
            "conversation_id": str(conversation["_id"]),
            "role": "assistant",
            "text": ai_response,
            "track": track,
            "is_voice": False,
            "has_audio_response": False,
            "created_at": datetime.utcnow()
        }
        assistant_msg_result = await db.messages.insert_one(assistant_message)
        
        # Update conversation
        await db.conversations.update_one(
            {"_id": conversation["_id"]},
            {
                "$set": {
                    "current_track": track,
                    "updated_at": datetime.utcnow()
                },
                "$inc": {"message_count": 2}
            }
        )
        
        # Background: extract learnings (run async)
        if conversation.get("message_count", 0) % 5 == 0:  # Every 5 messages
            # Note: In production, use a task queue like Celery
            await learning_service.extract_and_update_learnings(
                user_id=message.user_id,
                conversation_history=conversation_history + [
                    {"role": "user", "text": message.text},
                    {"role": "assistant", "text": ai_response}
                ]
            )
        
        return MessageResponse(
            id=str(assistant_msg_result.inserted_id),
            conversation_id=str(conversation["_id"]),
            role="assistant",
            text=ai_response,
            track=track,
            is_voice=False,
            has_audio_response=False,
            created_at=assistant_message["created_at"]
        )
    
    except Exception as e:
        logger.error(f"Error in send_message: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/learnings/{user_id}")
async def get_user_learnings(user_id: str):
    """Get learnings for a specific user"""
    try:
        learnings = await db.learnings.find_one({"user_id": user_id})
        
        if learnings:
            return {
                "success": True,
                "learnings": learnings.get("data", {})
            }
        else:
            return {
                "success": False,
                "learnings": None
            }
    except Exception as e:
        logger.error(f"Error getting learnings: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/chat/history/{user_id}")
async def get_chat_history(user_id: str, limit: int = 50):
    """Get chat history for a user"""
    conversation = await db.conversations.find_one({"user_id": user_id})
    if not conversation:
        return {"messages": []}
    
    messages = await db.messages.find(
        {"conversation_id": str(conversation["_id"])}
    ).sort("created_at", 1).limit(limit).to_list(limit)
    
    formatted_messages = []
    for msg in messages:
        formatted_messages.append({
            "id": str(msg["_id"]),
            "role": msg["role"],
            "text": msg["text"],
            "track": msg.get("track"),
            "is_voice": msg.get("is_voice", False),
            "audio_duration": msg.get("audio_duration"),
            "has_audio_response": msg.get("has_audio_response", False),
            "created_at": msg["created_at"].isoformat()
        })
    
    return {"messages": formatted_messages}

# ============================================================================
# AUDIO ROUTES
# ============================================================================

@api_router.post("/audio/transcribe")
async def transcribe_audio(file: UploadFile = File(...)):
    """Transcribe audio file using Whisper API"""
    try:
        # Read file content
        content = await file.read()
        
        # Transcribe using Whisper
        transcription = await whisper_service.transcribe(content, file.filename)
        
        return {
            "success": True,
            "text": transcription["text"],
            "duration": transcription.get("duration")
        }
    
    except Exception as e:
        logger.error(f"Transcription error: {str(e)}")
        return {
            "success": False,
            "error": str(e)
        }

@api_router.post("/audio/synthesize")
async def synthesize_speech(
    text: str = Form(...),
    voice: str = Form("alloy")
):
    """Synthesize speech from text using OpenAI TTS"""
    try:
        # Generate audio
        audio_data = await tts_service.synthesize(text, voice)
        
        # Return audio as streaming response
        return StreamingResponse(
            io.BytesIO(audio_data),
            media_type="audio/mpeg",
            headers={
                "Content-Disposition": "attachment; filename=speech.mp3"
            }
        )
    
    except Exception as e:
        logger.error(f"TTS error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# TRACK ROUTES
# ============================================================================

@api_router.post("/track/select")
async def select_track(request: TrackSelectorRequest):
    """Set user's focus track"""
    conversation = await db.conversations.find_one({"user_id": request.user_id})
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    await db.conversations.update_one(
        {"_id": conversation["_id"]},
        {"$set": {"current_track": request.track, "updated_at": datetime.utcnow()}}
    )
    
    return {"success": True, "track": request.track}

# ============================================================================
# INTRO/MATCHING ROUTES
# ============================================================================

@api_router.get("/intros/{user_id}")
async def get_intros(user_id: str):
    """Get intro suggestions for a user"""
    intros = await db.intros.find(
        {"$or": [{"from_user_id": user_id}, {"to_user_id": user_id}]}
    ).sort("created_at", -1).to_list(20)
    
    formatted_intros = []
    intro_ids_to_mark = []
    
    for intro in intros:
        # Get other user info
        other_user_id = intro["to_user_id"] if intro["from_user_id"] == user_id else intro["from_user_id"]
        other_user = await db.users.find_one({"_id": ObjectId(other_user_id)})
        
        # Determine if this intro is new for the current user
        is_new = False
        if intro["from_user_id"] == user_id:
            is_new = not intro.get("from_user_notified", False)
            if is_new:
                intro_ids_to_mark.append((intro["_id"], "from"))
        else:
            is_new = not intro.get("to_user_notified", False)
            if is_new:
                intro_ids_to_mark.append((intro["_id"], "to"))
        
        formatted_intros.append({
            "id": str(intro["_id"]),
            "from_user_id": intro["from_user_id"],
            "to_user_id": intro["to_user_id"],
            "other_user": {
                "id": other_user_id,
                "name": other_user.get("name", "User"),
                "city": other_user.get("city"),
                "current_role": other_user.get("current_role")
            },
            "reason": intro["reason"],
            "status": intro["status"],
            "is_new": is_new,
            "created_at": intro["created_at"].isoformat()
        })
    
    # Mark intros as notified
    for intro_id, user_type in intro_ids_to_mark:
        if user_type == "from":
            await db.intros.update_one(
                {"_id": intro_id},
                {"$set": {"from_user_notified": True, "updated_at": datetime.utcnow()}}
            )
        else:
            await db.intros.update_one(
                {"_id": intro_id},
                {"$set": {"to_user_notified": True, "updated_at": datetime.utcnow()}}
            )
    
    return {"intros": formatted_intros}

@api_router.post("/intros/action")
async def intro_action(request: IntroActionRequest):
    """Accept or decline an intro"""
    intro = await db.intros.find_one({"_id": ObjectId(request.intro_id)})
    if not intro:
        raise HTTPException(status_code=404, detail="Intro not found")
    
    if request.action not in ["accept", "decline"]:
        raise HTTPException(status_code=400, detail="Invalid action")
    
    new_status = "accepted" if request.action == "accept" else "declined"
    
    await db.intros.update_one(
        {"_id": ObjectId(request.intro_id)},
        {"$set": {"status": new_status, "updated_at": datetime.utcnow()}}
    )
    
    return {"success": True, "status": new_status}

@api_router.post("/intros/generate/{user_id}")
async def generate_intro(user_id: str):
    """Generate intro suggestions for a user (admin/background job)"""
    try:
        suggestions = await matching_service.find_matches(user_id)
        
        # Create intro records
        for suggestion in suggestions:
            intro = {
                "from_user_id": user_id,
                "to_user_id": suggestion["user_id"],
                "reason": suggestion["reason"],
                "status": "pending",
                "match_score": suggestion["score"],
                "from_user_notified": False,
                "to_user_notified": False,
                "created_at": datetime.utcnow(),
                "updated_at": datetime.utcnow()
            }
            await db.intros.insert_one(intro)
        
        return {
            "success": True,
            "suggestions_count": len(suggestions)
        }
    
    except Exception as e:
        logger.error(f"Matching error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# PEER MESSAGING ROUTES (User-to-User Chat)
# ============================================================================

class PeerMessageCreate(BaseModel):
    from_user_id: str
    to_user_id: str
    text: str

class PeerMessageResponse(BaseModel):
    id: str
    peer_conversation_id: str
    from_user_id: str
    to_user_id: str
    text: str
    created_at: datetime

@api_router.post("/peer/conversations/create")
async def create_peer_conversation(from_user_id: str, to_user_id: str):
    """Create or get existing peer conversation between two users"""
    try:
        # Check if conversation already exists (either direction)
        existing = await db.peer_conversations.find_one({
            "$or": [
                {"user1_id": from_user_id, "user2_id": to_user_id},
                {"user1_id": to_user_id, "user2_id": from_user_id}
            ]
        })
        
        if existing:
            return {
                "conversation_id": str(existing["_id"]),
                "user1_id": existing["user1_id"],
                "user2_id": existing["user2_id"]
            }
        
        # Create new conversation
        conversation = {
            "user1_id": from_user_id,
            "user2_id": to_user_id,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
            "message_count": 0
        }
        result = await db.peer_conversations.insert_one(conversation)
        
        return {
            "conversation_id": str(result.inserted_id),
            "user1_id": from_user_id,
            "user2_id": to_user_id
        }
    
    except Exception as e:
        logger.error(f"Error creating peer conversation: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/peer/conversations/{user_id}")
async def get_user_peer_conversations(user_id: str):
    """Get all peer conversations for a user"""
    try:
        # Find all conversations where user is participant
        conversations = await db.peer_conversations.find({
            "$or": [
                {"user1_id": user_id},
                {"user2_id": user_id}
            ]
        }).sort("updated_at", -1).to_list(50)
        
        result = []
        for conv in conversations:
            # Get other user ID
            other_user_id = conv["user2_id"] if conv["user1_id"] == user_id else conv["user1_id"]
            
            # Get other user info
            other_user = await db.users.find_one({"_id": ObjectId(other_user_id)})
            
            # Get last message
            last_message = await db.peer_messages.find_one(
                {"peer_conversation_id": str(conv["_id"])},
                sort=[("created_at", -1)]
            )
            
            result.append({
                "conversation_id": str(conv["_id"]),
                "other_user": {
                    "id": other_user_id,
                    "name": other_user.get("name", "User"),
                    "city": other_user.get("city"),
                    "current_role": other_user.get("current_role")
                },
                "last_message": last_message.get("text") if last_message else None,
                "last_message_at": last_message.get("created_at").isoformat() if last_message else conv["created_at"].isoformat(),
                "message_count": conv.get("message_count", 0)
            })
        
        return {"conversations": result}
    
    except Exception as e:
        logger.error(f"Error getting peer conversations: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.post("/peer/messages", response_model=PeerMessageResponse)
async def send_peer_message(message: PeerMessageCreate):
    """Send a message in a peer conversation"""
    try:
        # Get or create conversation
        conversation = await db.peer_conversations.find_one({
            "$or": [
                {"user1_id": message.from_user_id, "user2_id": message.to_user_id},
                {"user1_id": message.to_user_id, "user2_id": message.from_user_id}
            ]
        })
        
        if not conversation:
            # Create conversation if it doesn't exist
            conversation = {
                "user1_id": message.from_user_id,
                "user2_id": message.to_user_id,
                "created_at": datetime.utcnow(),
                "updated_at": datetime.utcnow(),
                "message_count": 0,
                "status": "active"
            }
            conv_result = await db.peer_conversations.insert_one(conversation)
            conversation["_id"] = conv_result.inserted_id
        
        # Check if conversation is ended
        if conversation.get("status") == "ended":
            raise HTTPException(status_code=403, detail="This conversation has been ended")
        
        # Moderate message content
        moderation_result = moderation_service.moderate(message.text)
        
        if not moderation_result["allowed"]:
            logger.warning(f"Message blocked from {message.from_user_id}: {moderation_result['reason']}")
            raise HTTPException(status_code=400, detail=moderation_result["reason"])
        
        # Log moderation flags if any
        if moderation_result["flags"]:
            moderation_service.log_message(message.from_user_id, message.text, moderation_result)
        
        # Save message
        peer_message = {
            "peer_conversation_id": str(conversation["_id"]),
            "from_user_id": message.from_user_id,
            "to_user_id": message.to_user_id,
            "text": message.text,
            "moderation_flags": moderation_result.get("flags", []),
            "created_at": datetime.utcnow()
        }
        result = await db.peer_messages.insert_one(peer_message)
        
        # Update conversation
        await db.peer_conversations.update_one(
            {"_id": conversation["_id"]},
            {
                "$set": {"updated_at": datetime.utcnow()},
                "$inc": {"message_count": 1}
            }
        )
        
        return PeerMessageResponse(
            id=str(result.inserted_id),
            peer_conversation_id=str(conversation["_id"]),
            from_user_id=message.from_user_id,
            to_user_id=message.to_user_id,
            text=message.text,
            created_at=peer_message["created_at"]
        )
    
    except Exception as e:
        logger.error(f"Error sending peer message: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/peer/messages/{conversation_id}")
async def get_peer_messages(conversation_id: str, limit: int = 50):
    """Get messages in a peer conversation"""
    try:
        messages = await db.peer_messages.find(
            {"peer_conversation_id": conversation_id}
        ).sort("created_at", 1).limit(limit).to_list(limit)
        
        formatted_messages = []
        for msg in messages:
            formatted_messages.append({
                "id": str(msg["_id"]),
                "from_user_id": msg["from_user_id"],
                "to_user_id": msg["to_user_id"],
                "text": msg["text"],
                "created_at": msg["created_at"].isoformat()
            })
        
        return {"messages": formatted_messages}
    
    except Exception as e:
        logger.error(f"Error getting peer messages: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.post("/peer/conversations/{conversation_id}/end")
async def end_peer_conversation(conversation_id: str, user_id: str):
    """End a peer conversation (user can leave/end chat)"""
    try:
        # Get conversation
        conversation = await db.peer_conversations.find_one({"_id": ObjectId(conversation_id)})
        
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        # Check if user is part of conversation
        if user_id not in [conversation["user1_id"], conversation["user2_id"]]:
            raise HTTPException(status_code=403, detail="Not authorized")
        
        # Mark conversation as ended
        await db.peer_conversations.update_one(
            {"_id": ObjectId(conversation_id)},
            {
                "$set": {
                    "status": "ended",
                    "ended_by": user_id,
                    "ended_at": datetime.utcnow()
                }
            }
        )
        
        return {"success": True, "message": "Conversation ended"}
    
    except Exception as e:
        logger.error(f"Error ending conversation: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# ADMIN ROUTES (Manual Matchmaking)
# ============================================================================

@api_router.get("/admin/users")
async def get_all_users_for_admin():
    """Get all users for admin panel with message count and learnings status"""
    try:
        users = await db.users.find({}).sort("created_at", -1).to_list(500)
        
        formatted_users = []
        for user in users:
            user_id = str(user["_id"])
            
            # Get conversation to check message count
            conversation = await db.conversations.find_one({"user_id": user_id})
            message_count = conversation.get("message_count", 0) if conversation else 0
            
            # Check if learnings exist
            learnings = await db.learnings.find_one({"user_id": user_id})
            has_learnings = learnings is not None
            
            formatted_users.append({
                "id": user_id,
                "name": user.get("name", "Unknown"),
                "city": user.get("city"),
                "current_role": user.get("current_role"),
                "intent": user.get("intent"),
                "open_to_intros": user.get("open_to_intros", True),
                "message_count": message_count,
                "learnings_count": 1 if has_learnings else 0,
                "created_at": user["created_at"].isoformat() if "created_at" in user else None
            })
        
        return {"users": formatted_users}
    
    except Exception as e:
        logger.error(f"Error getting users for admin: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/admin/matches/{user_id}")
async def get_potential_matches_for_admin(user_id: str):
    """Get potential matches for a user (admin view)"""
    try:
        # Get all other users
        users = await db.users.find({
            "_id": {"$ne": ObjectId(user_id)}
        }).to_list(500)
        
        # Filter out users who already have intros with this user
        existing_intros = await db.intros.find({
            "$or": [
                {"from_user_id": user_id},
                {"to_user_id": user_id}
            ]
        }).to_list(500)
        
        # Get all user IDs that already have intros with this user
        existing_intro_users = set()
        for intro in existing_intros:
            if intro.get("from_user_id") == user_id:
                existing_intro_users.add(intro.get("to_user_id"))
            else:
                existing_intro_users.add(intro.get("from_user_id"))
        existing_intro_users.add(user_id)  # Don't match with self
        
        matches = []
        for user in users:
            user_id_str = str(user["_id"])
            if user_id_str not in existing_intro_users:
                matches.append({
                    "id": user_id_str,
                    "name": user.get("name", "Unknown"),
                    "city": user.get("city"),
                    "current_role": user.get("current_role"),
                    "intent": user.get("intent")
                })
        
        return {"matches": matches}
    
    except Exception as e:
        logger.error(f"Error getting matches for admin: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

class AdminIntroCreate(BaseModel):
    from_user_id: str
    to_user_id: str
    reason: str

@api_router.get("/admin/learnings/{user_id}")
async def get_user_learnings_admin(user_id: str):
    """Get learnings for a specific user (admin view)"""
    try:
        learnings = await db.learnings.find_one({"user_id": user_id})
        
        if learnings:
            learnings["_id"] = str(learnings["_id"])
            return {"learnings": learnings}
        else:
            return {"learnings": None}
    
    except Exception as e:
        logger.error(f"Error getting learnings: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.post("/admin/create-intro")
async def create_intro_admin(intro: AdminIntroCreate):
    """Create an intro manually (admin action)"""
    try:
        # Check if intro already exists
        existing = await db.intros.find_one({
            "$or": [
                {"from_user_id": intro.from_user_id, "to_user_id": intro.to_user_id},
                {"from_user_id": intro.to_user_id, "to_user_id": intro.from_user_id}
            ]
        })
        
        if existing:
            return {"success": False, "error": "Introduction already exists"}
        
        # Create intro record
        intro_doc = {
            "from_user_id": intro.from_user_id,
            "to_user_id": intro.to_user_id,
            "reason": intro.reason,
            "status": "pending",
            "match_score": 1.0,  # Admin created
            "created_by": "admin",
            "from_user_notified": False,
            "to_user_notified": False,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow()
        }
        
        await db.intros.insert_one(intro_doc)
        
        return {"success": True}
    
    except Exception as e:
        logger.error(f"Error creating admin intro: {str(e)}")
        return {"success": False, "error": str(e)}

# ============================================================================
# FIREFLIES INTEGRATION ROUTES
# ============================================================================

class FirefliesConnectRequest(BaseModel):
    user_id: str
    api_key: str

class WarmIntroRequest(BaseModel):
    user_id: str
    contact_id: str
    target_user_id: str

@api_router.post("/fireflies/connect")
async def connect_fireflies(request: FirefliesConnectRequest):
    """Connect a Fireflies account by verifying and storing the API key."""
    try:
        # Verify the API key
        ff_user = await fireflies_service.verify_api_key(request.api_key)

        # Store connection
        await db.fireflies_connections.update_one(
            {"user_id": request.user_id},
            {
                "$set": {
                    "user_id": request.user_id,
                    "api_key": request.api_key,
                    "fireflies_email": ff_user.get("email"),
                    "fireflies_name": ff_user.get("name"),
                    "fireflies_user_id": ff_user.get("user_id"),
                    "num_transcripts": ff_user.get("num_transcripts", 0),
                    "connected_at": datetime.utcnow(),
                    "updated_at": datetime.utcnow(),
                },
            },
            upsert=True,
        )

        return {
            "success": True,
            "fireflies_user": {
                "email": ff_user.get("email"),
                "name": ff_user.get("name"),
                "num_transcripts": ff_user.get("num_transcripts", 0),
            },
        }
    except Exception as e:
        logger.error(f"Fireflies connect error: {str(e)}")
        raise HTTPException(status_code=400, detail=f"Failed to connect Fireflies: {str(e)}")

@api_router.get("/fireflies/status/{user_id}")
async def get_fireflies_status(user_id: str):
    """Check if user has Fireflies connected and get sync status."""
    conn = await db.fireflies_connections.find_one({"user_id": user_id})
    if not conn:
        return {"connected": False}

    return {
        "connected": True,
        "fireflies_email": conn.get("fireflies_email"),
        "fireflies_name": conn.get("fireflies_name"),
        "num_transcripts": conn.get("num_transcripts", 0),
        "transcript_count": conn.get("transcript_count", 0),
        "last_synced_at": conn.get("last_synced_at").isoformat() if conn.get("last_synced_at") else None,
        "connected_at": conn.get("connected_at").isoformat() if conn.get("connected_at") else None,
    }

@api_router.post("/fireflies/sync/{user_id}")
async def sync_fireflies(user_id: str):
    """Sync transcripts from Fireflies and build contact database."""
    try:
        result = await fireflies_service.sync_user_transcripts(user_id)
        return {"success": True, **result}
    except Exception as e:
        logger.error(f"Fireflies sync error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/fireflies/network/{user_id}")
async def get_network(user_id: str, sort_by: str = "meeting_count"):
    """Get the user's network of contacts from Fireflies meetings."""
    try:
        contacts = await fireflies_service.get_user_contacts(user_id, sort_by)
        return {"contacts": contacts, "total": len(contacts)}
    except Exception as e:
        logger.error(f"Network fetch error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/fireflies/contact/{user_id}/{contact_id}")
async def get_contact_detail(user_id: str, contact_id: str):
    """Get detailed data for a single contact."""
    try:
        contact = await fireflies_service.get_contact_detail(user_id, contact_id)
        if not contact:
            raise HTTPException(status_code=404, detail="Contact not found")
        return contact
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Contact detail error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.post("/fireflies/profile/{user_id}/{contact_id}")
async def build_contact_profile(user_id: str, contact_id: str):
    """Generate an AI-powered profile for a contact."""
    try:
        profile = await profile_builder_service.build_contact_profile(user_id, contact_id)
        # Convert datetime for JSON serialization
        if "generated_at" in profile:
            profile["generated_at"] = profile["generated_at"].isoformat()
        return {"success": True, "profile": profile}
    except Exception as e:
        logger.error(f"Profile build error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.get("/fireflies/profile/{user_id}/{contact_id}")
async def get_contact_profile(user_id: str, contact_id: str):
    """Get an existing generated profile for a contact."""
    try:
        profile = await db.fireflies_profiles.find_one({
            "user_id": user_id,
            "contact_id": contact_id,
        })
        if not profile:
            return {"profile": None}

        profile["_id"] = str(profile["_id"])
        if "generated_at" in profile and hasattr(profile["generated_at"], "isoformat"):
            profile["generated_at"] = profile["generated_at"].isoformat()
        return {"profile": profile}
    except Exception as e:
        logger.error(f"Profile fetch error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.post("/fireflies/warm-intro")
async def generate_warm_intro(request: WarmIntroRequest):
    """Generate a warm introduction between a Fireflies contact and a ChekInn user."""
    try:
        intro_context = await profile_builder_service.get_warm_intro_context(
            user_id=request.user_id,
            contact_id=request.contact_id,
            target_user_id=request.target_user_id,
        )
        return {"success": True, **intro_context}
    except Exception as e:
        logger.error(f"Warm intro error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@api_router.post("/fireflies/disconnect/{user_id}")
async def disconnect_fireflies(user_id: str):
    """Disconnect Fireflies account and remove stored data."""
    try:
        await db.fireflies_connections.delete_one({"user_id": user_id})
        await db.fireflies_contacts.delete_many({"user_id": user_id})
        await db.fireflies_meetings.delete_many({"user_id": user_id})
        await db.fireflies_profiles.delete_many({"user_id": user_id})
        return {"success": True}
    except Exception as e:
        logger.error(f"Fireflies disconnect error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# ANALYTICS ROUTES
# ============================================================================

@api_router.get("/analytics", response_model=AnalyticsResponse)
async def get_analytics():
    """Get app analytics"""
    # Count users
    total_users = await db.users.count_documents({})
    
    # Count active users (users with messages in last 7 days)
    seven_days_ago = datetime.utcnow()
    seven_days_ago = seven_days_ago.replace(day=seven_days_ago.day - 7)
    active_conversations = await db.conversations.find(
        {"updated_at": {"$gte": seven_days_ago}}
    ).distinct("user_id")
    active_users = len(active_conversations)
    
    # Count conversations and messages
    total_conversations = await db.conversations.count_documents({})
    total_messages = await db.messages.count_documents({})
    total_voice_messages = await db.messages.count_documents({"is_voice": True})
    
    # Track distribution
    track_pipeline = [
        {"$match": {"track": {"$ne": None}}},
        {"$group": {"_id": "$track", "count": {"$sum": 1}}}
    ]
    track_results = await db.messages.aggregate(track_pipeline).to_list(10)
    track_distribution = {item["_id"]: item["count"] for item in track_results}
    
    # Intro stats
    intros_suggested = await db.intros.count_documents({})
    intros_accepted = await db.intros.count_documents({"status": "accepted"})
    intros_declined = await db.intros.count_documents({"status": "declined"})
    
    # Power users (50+ messages)
    power_user_pipeline = [
        {"$group": {"_id": "$conversation_id", "count": {"$sum": 1}}},
        {"$match": {"count": {"$gte": 50}}}
    ]
    power_user_results = await db.messages.aggregate(power_user_pipeline).to_list(1000)
    power_users = len(power_user_results)
    
    return AnalyticsResponse(
        total_users=total_users,
        active_users=active_users,
        total_conversations=total_conversations,
        total_messages=total_messages,
        total_voice_messages=total_voice_messages,
        track_distribution=track_distribution,
        intros_suggested=intros_suggested,
        intros_accepted=intros_accepted,
        intros_declined=intros_declined,
        power_users=power_users
    )

# ============================================================================
# ROOT & HEALTH
# ============================================================================

@api_router.get("/")
async def root():
    return {"message": "Chekinn API - Voice-First Companion"}

@api_router.get("/health")
async def health():
    return {"status": "healthy"}

# ============================================================================
# ADMIN WEB PANEL
# ============================================================================

@api_router.get("/admin", response_class=HTMLResponse)
async def admin_panel(password: str = None):
    """Serve the simple admin panel - permanent ops dashboard with basic password protection"""
    # Simple password check - change this to your preferred password
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "chekinn2024")
    
    html_path = ROOT_DIR.parent / "chekinn-admin-panel.html"
    with open(html_path, 'r') as f:
        html_content = f.read()
    
    # If no password provided, show login form
    if not password:
        return HTMLResponse(content="""
<!DOCTYPE html>
<html>
<head>
    <title>Chekinn Admin - Login</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        .login-box {
            background: white;
            padding: 40px;
            border-radius: 12px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.2);
            width: 100%;
            max-width: 400px;
        }
        h1 {
            color: #333;
            margin-bottom: 10px;
            text-align: center;
        }
        .subtitle {
            color: #666;
            text-align: center;
            margin-bottom: 30px;
            font-size: 14px;
        }
        input {
            width: 100%;
            padding: 12px;
            border: 1px solid #ddd;
            border-radius: 6px;
            font-size: 16px;
            margin-bottom: 20px;
        }
        button {
            width: 100%;
            padding: 12px;
            background: #4A90E2;
            color: white;
            border: none;
            border-radius: 6px;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
            transition: opacity 0.2s;
        }
        button:hover {
            opacity: 0.9;
        }
        .error {
            color: #dc3545;
            text-align: center;
            margin-top: 10px;
            font-size: 14px;
        }
    </style>
</head>
<body>
    <div class="login-box">
        <h1>🔐 Chekinn Admin</h1>
        <p class="subtitle">Enter password to access the admin panel</p>
        <form method="get">
            <input type="password" name="password" placeholder="Enter password" required autofocus>
            <button type="submit">Access Admin Panel</button>
        </form>
        <div class="error" id="error"></div>
    </div>
    <script>
        const urlParams = new URLSearchParams(window.location.search);
        if (urlParams.get('error')) {
            document.getElementById('error').textContent = 'Incorrect password. Please try again.';
        }
    </script>
</body>
</html>
        """)
    
    # Check password
    if password != ADMIN_PASSWORD:
        return HTMLResponse(content="""
<!DOCTYPE html>
<html>
<head>
    <title>Chekinn Admin - Login</title>
    <meta http-equiv="refresh" content="2;url=/api/admin?error=1">
    <style>
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            color: white;
            text-align: center;
        }
    </style>
</head>
<body>
    <div>
        <h1>❌ Incorrect Password</h1>
        <p>Redirecting...</p>
    </div>
</body>
</html>
        """)
    
    # Password correct, serve admin panel
    return HTMLResponse(content=html_content)

# Include router
app.include_router(api_router)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
