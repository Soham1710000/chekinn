import logging
import json
from datetime import datetime
from emergentintegrations.llm.chat import LlmChat, UserMessage
import os
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)


class ProfileBuilderService:
    """Builds rich contact profiles from Fireflies conversation data using AI."""

    def __init__(self, db):
        self.db = db
        self.api_key = os.getenv("EMERGENT_LLM_KEY")

    async def build_contact_profile(self, user_id: str, contact_id: str) -> dict:
        """Build a detailed profile for a contact using their conversation data."""
        from bson import ObjectId

        contact = await self.db.fireflies_contacts.find_one({
            "_id": ObjectId(contact_id),
            "user_id": user_id,
        })
        if not contact:
            raise Exception("Contact not found")

        # Gather all the raw data
        name = contact.get("name", "Unknown")
        meeting_count = contact.get("meeting_count", 0)
        total_duration = contact.get("total_duration_seconds", 0)
        meeting_titles = contact.get("meeting_titles", [])
        sample_sentences = contact.get("sample_sentences", [])
        word_count = contact.get("word_count", 0)
        first_meeting = contact.get("first_meeting_date")
        last_meeting = contact.get("last_meeting_date")

        # Build prompt for AI profile generation
        prompt = self._build_profile_prompt(
            name=name,
            meeting_count=meeting_count,
            total_duration=total_duration,
            meeting_titles=meeting_titles,
            sample_sentences=sample_sentences,
            word_count=word_count,
            first_meeting=first_meeting,
            last_meeting=last_meeting,
        )

        # Generate profile via AI
        profile = await self._generate_profile(prompt)

        # Compute relationship strength score
        strength = self._compute_relationship_strength(
            meeting_count=meeting_count,
            total_duration=total_duration,
            word_count=word_count,
            first_meeting=first_meeting,
            last_meeting=last_meeting,
        )

        # Store the generated profile
        profile_doc = {
            "user_id": user_id,
            "contact_id": contact_id,
            "contact_name": name,
            "profile": profile,
            "relationship_strength": strength,
            "meeting_count": meeting_count,
            "total_duration_seconds": total_duration,
            "generated_at": datetime.utcnow(),
        }

        await self.db.fireflies_profiles.update_one(
            {"user_id": user_id, "contact_id": contact_id},
            {"$set": profile_doc},
            upsert=True,
        )

        return profile_doc

    def _build_profile_prompt(
        self,
        name: str,
        meeting_count: int,
        total_duration: int,
        meeting_titles: list,
        sample_sentences: list,
        word_count: int,
        first_meeting,
        last_meeting,
    ) -> str:
        duration_hours = round(total_duration / 3600, 1) if total_duration else 0
        titles_text = "\n".join(f"- {t}" for t in meeting_titles[:10]) if meeting_titles else "None available"
        sentences_text = "\n".join(f"- \"{s}\"" for s in sample_sentences[:10]) if sample_sentences else "None available"

        return f"""Analyze the following data about a professional contact named "{name}" and build a detailed profile.

## Meeting Data
- Total meetings: {meeting_count}
- Total time spent in meetings: {duration_hours} hours
- Total words spoken: {word_count}
- First met: {first_meeting or 'Unknown'}
- Last interaction: {last_meeting or 'Unknown'}

## Meeting Topics
{titles_text}

## Sample Things They Said
{sentences_text}

## Generate a JSON profile with these fields:
{{
  "summary": "2-3 sentence summary of who this person is and what they do",
  "likely_role": "their most likely professional role/title",
  "expertise_areas": ["list of 3-5 areas they seem knowledgeable about"],
  "what_they_bring": "what this person can bring to the table in a professional context",
  "conversation_topics": ["top 3-5 topics they frequently discuss"],
  "communication_style": "brief description of how they communicate (verbose, concise, technical, etc.)",
  "potential_intro_value": "why someone might want a warm intro to this person",
  "suggested_context_for_intro": "a natural way to introduce this person to someone else"
}}

Respond ONLY with valid JSON. Infer what you can from meeting titles and their actual words. Be specific and insightful, not generic."""

    async def _generate_profile(self, prompt: str) -> dict:
        try:
            chat = LlmChat(
                api_key=self.api_key,
                session_id="profile_builder",
                system_message="You are a professional networking analyst. Generate insightful contact profiles from meeting data. Respond ONLY with valid JSON.",
            ).with_model("gemini", "gemini-2.5-flash")

            message = UserMessage(text=prompt)
            response = await chat.send_message(message)

            # Clean and parse JSON
            cleaned = response.strip()
            if cleaned.startswith("```json"):
                cleaned = cleaned[7:]
            if cleaned.startswith("```"):
                cleaned = cleaned[3:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            cleaned = cleaned.strip()

            return json.loads(cleaned)
        except json.JSONDecodeError:
            logger.error(f"Failed to parse profile JSON: {response}")
            return {
                "summary": "Profile generation incomplete. More conversation data needed.",
                "likely_role": "Unknown",
                "expertise_areas": [],
                "what_they_bring": "Insufficient data",
                "conversation_topics": [],
                "communication_style": "Unknown",
                "potential_intro_value": "Insufficient data",
                "suggested_context_for_intro": "Insufficient data",
            }
        except Exception as e:
            logger.error(f"Profile generation error: {str(e)}")
            return {
                "summary": "Could not generate profile at this time.",
                "likely_role": "Unknown",
                "expertise_areas": [],
                "what_they_bring": "Error during generation",
                "conversation_topics": [],
                "communication_style": "Unknown",
                "potential_intro_value": "Error during generation",
                "suggested_context_for_intro": "Error during generation",
            }

    def _compute_relationship_strength(
        self,
        meeting_count: int,
        total_duration: int,
        word_count: int,
        first_meeting,
        last_meeting,
    ) -> dict:
        """Compute a relationship strength score (0-100) with breakdown."""
        # Frequency score (0-30): more meetings = stronger
        freq_score = min(30, meeting_count * 5)

        # Duration score (0-25): more total time = stronger
        hours = total_duration / 3600 if total_duration else 0
        dur_score = min(25, hours * 5)

        # Engagement score (0-25): more words = more engaged
        eng_score = min(25, (word_count / 500) * 5) if word_count else 0

        # Recency score (0-20): more recent = stronger
        recency_score = 10  # default
        if last_meeting:
            try:
                if isinstance(last_meeting, (int, float)):
                    last_dt = datetime.fromtimestamp(last_meeting / 1000)
                else:
                    last_dt = datetime.fromisoformat(str(last_meeting).replace("Z", "+00:00"))
                days_ago = (datetime.utcnow() - last_dt.replace(tzinfo=None)).days
                if days_ago <= 7:
                    recency_score = 20
                elif days_ago <= 30:
                    recency_score = 15
                elif days_ago <= 90:
                    recency_score = 10
                elif days_ago <= 180:
                    recency_score = 5
                else:
                    recency_score = 2
            except Exception:
                recency_score = 10

        total = round(freq_score + dur_score + eng_score + recency_score)

        # Determine label
        if total >= 75:
            label = "strong"
        elif total >= 50:
            label = "moderate"
        elif total >= 25:
            label = "light"
        else:
            label = "acquaintance"

        return {
            "score": min(100, total),
            "label": label,
            "breakdown": {
                "frequency": round(freq_score),
                "duration": round(dur_score),
                "engagement": round(eng_score),
                "recency": round(recency_score),
            },
        }

    async def get_warm_intro_context(
        self, user_id: str, contact_id: str, target_user_id: str
    ) -> dict:
        """Generate warm introduction context between a Fireflies contact and a ChekInn user."""
        from bson import ObjectId

        # Get contact profile
        profile = await self.db.fireflies_profiles.find_one({
            "user_id": user_id,
            "contact_id": contact_id,
        })

        # Get target ChekInn user info
        target_user = await self.db.users.find_one({"_id": ObjectId(target_user_id)})
        target_learnings = await self.db.learnings.find_one({"user_id": target_user_id})

        if not profile or not target_user:
            raise Exception("Profile or target user not found")

        contact_profile = profile.get("profile", {})
        contact_name = profile.get("contact_name", "Unknown")

        target_info = {
            "name": target_user.get("name"),
            "role": target_user.get("current_role"),
            "intent": target_user.get("intent"),
            "learnings": target_learnings.get("data") if target_learnings else None,
        }

        # Generate warm intro message
        prompt = f"""Generate a warm introduction message.

## Person A (the contact from meetings):
Name: {contact_name}
Profile: {json.dumps(contact_profile, indent=2)}

## Person B (the ChekInn user):
Name: {target_info['name']}
Role: {target_info['role']}
Intent: {target_info['intent']}

Generate a JSON response:
{{
  "intro_message": "A natural, warm 2-3 sentence intro message the user could send to Person A about Person B",
  "connection_reason": "Why these two people should meet (1-2 sentences)",
  "talking_points": ["3 suggested conversation starters for when they connect"]
}}

Respond ONLY with valid JSON. Make it feel human and genuine, not transactional."""

        try:
            chat = LlmChat(
                api_key=self.api_key,
                session_id="warm_intro",
                system_message="You write warm, genuine professional introductions. Respond ONLY with valid JSON.",
            ).with_model("gemini", "gemini-2.5-flash")

            message = UserMessage(text=prompt)
            response = await chat.send_message(message)

            cleaned = response.strip()
            if cleaned.startswith("```json"):
                cleaned = cleaned[7:]
            if cleaned.startswith("```"):
                cleaned = cleaned[3:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            cleaned = cleaned.strip()

            return json.loads(cleaned)
        except Exception as e:
            logger.error(f"Warm intro generation error: {str(e)}")
            return {
                "intro_message": f"I'd love to connect you with {contact_name}. I think you two would have a great conversation.",
                "connection_reason": "Shared professional interests",
                "talking_points": [
                    "What are you currently working on?",
                    "What's been keeping you busy lately?",
                    "Any interesting projects on the horizon?",
                ],
            }
