import logging
import httpx
from typing import Optional
from datetime import datetime

logger = logging.getLogger(__name__)

FIREFLIES_GRAPHQL_URL = "https://api.fireflies.ai/graphql"


class FirefliesService:
    def __init__(self, db):
        self.db = db

    def _headers(self, api_key: str) -> dict:
        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

    async def _graphql(self, api_key: str, query: str, variables: dict = None) -> dict:
        async with httpx.AsyncClient(timeout=30) as client:
            payload = {"query": query}
            if variables:
                payload["variables"] = variables
            resp = await client.post(
                FIREFLIES_GRAPHQL_URL,
                json=payload,
                headers=self._headers(api_key),
            )
            resp.raise_for_status()
            data = resp.json()
            if "errors" in data:
                raise Exception(f"Fireflies API error: {data['errors']}")
            return data.get("data", {})

    async def verify_api_key(self, api_key: str) -> dict:
        """Verify a Fireflies API key and return user info."""
        query = """
        query {
            user {
                user_id
                email
                name
                num_transcripts
            }
        }
        """
        data = await self._graphql(api_key, query)
        return data.get("user", {})

    async def fetch_transcripts(
        self,
        api_key: str,
        limit: int = 50,
        skip: int = 0,
    ) -> list:
        """Fetch recent transcripts with participant and speaker data."""
        query = """
        query Transcripts($limit: Int, $skip: Int) {
            transcripts(limit: $limit, skip: $skip) {
                id
                title
                date
                dateString
                duration
                participants
                speakers {
                    id
                    name
                }
                sentences {
                    speaker_name
                    text
                    start_time
                    end_time
                }
                host_email
                organizer_email
                fireflies_users
                transcript_url
            }
        }
        """
        variables = {"limit": limit, "skip": skip}
        data = await self._graphql(api_key, query, variables)
        return data.get("transcripts", [])

    async def fetch_transcript_detail(self, api_key: str, transcript_id: str) -> dict:
        """Fetch full detail for a single transcript."""
        query = """
        query Transcript($transcriptId: String!) {
            transcript(id: $transcriptId) {
                id
                title
                date
                dateString
                duration
                participants
                speakers {
                    id
                    name
                }
                sentences {
                    speaker_name
                    speaker_id
                    text
                    raw_text
                    start_time
                    end_time
                }
                host_email
                organizer_email
                fireflies_users
                transcript_url
            }
        }
        """
        data = await self._graphql(api_key, query, {"transcriptId": transcript_id})
        return data.get("transcript", {})

    async def sync_user_transcripts(self, user_id: str) -> dict:
        """Pull all transcripts for a user and store contact/meeting data in MongoDB."""
        # Get the user's stored Fireflies API key
        ff_conn = await self.db.fireflies_connections.find_one({"user_id": user_id})
        if not ff_conn or not ff_conn.get("api_key"):
            raise Exception("Fireflies not connected for this user")

        api_key = ff_conn["api_key"]
        all_transcripts = []
        skip = 0
        batch_size = 50

        # Paginate through all transcripts
        while True:
            batch = await self.fetch_transcripts(api_key, limit=batch_size, skip=skip)
            if not batch:
                break
            all_transcripts.extend(batch)
            skip += batch_size
            if len(batch) < batch_size:
                break

        # Process each transcript into contacts and meetings
        contacts_map: dict = {}  # email/name -> aggregated data
        meetings = []

        for transcript in all_transcripts:
            transcript_id = transcript.get("id")
            title = transcript.get("title", "Untitled Meeting")
            date = transcript.get("date")
            duration = transcript.get("duration", 0)
            participants = transcript.get("participants") or []
            speakers = transcript.get("speakers") or []
            sentences = transcript.get("sentences") or []

            # Build speaker name list
            speaker_names = list({s.get("name", "Unknown") for s in speakers})

            # Build per-speaker word counts from sentences
            speaker_word_counts: dict = {}
            speaker_topics: dict = {}
            for sentence in sentences:
                sname = sentence.get("speaker_name", "Unknown")
                text = sentence.get("text", "")
                words = text.split()
                speaker_word_counts[sname] = speaker_word_counts.get(sname, 0) + len(words)
                # Crude topic extraction: grab notable noun-like phrases
                # (real NLP would be better, but this gives signal)
                if len(words) > 3:
                    if sname not in speaker_topics:
                        speaker_topics[sname] = []
                    speaker_topics[sname].append(text)

            meeting_record = {
                "transcript_id": transcript_id,
                "title": title,
                "date": date,
                "duration": duration,
                "participants": participants,
                "speaker_names": speaker_names,
            }
            meetings.append(meeting_record)

            # Aggregate contact data per speaker/participant
            all_people = set()
            for p in participants:
                all_people.add(p)
            for s in speaker_names:
                all_people.add(s)

            for person in all_people:
                if person not in contacts_map:
                    contacts_map[person] = {
                        "name": person,
                        "emails": [],
                        "meeting_count": 0,
                        "total_duration_seconds": 0,
                        "first_meeting_date": date,
                        "last_meeting_date": date,
                        "meeting_titles": [],
                        "word_count": 0,
                        "sample_sentences": [],
                    }

                c = contacts_map[person]
                c["meeting_count"] += 1
                c["total_duration_seconds"] += duration or 0
                c["meeting_titles"].append(title)

                if date:
                    if not c["first_meeting_date"] or date < c["first_meeting_date"]:
                        c["first_meeting_date"] = date
                    if not c["last_meeting_date"] or date > c["last_meeting_date"]:
                        c["last_meeting_date"] = date

                # If this person is also in participants (email form), store email
                if "@" in person:
                    if person not in c["emails"]:
                        c["emails"].append(person)

                # Attach word count and sample sentences from this transcript
                wc = speaker_word_counts.get(person, 0)
                c["word_count"] += wc
                topic_sentences = speaker_topics.get(person, [])
                # Keep up to 10 sample sentences total
                remaining = 10 - len(c["sample_sentences"])
                if remaining > 0:
                    c["sample_sentences"].extend(topic_sentences[:remaining])

        # Store to MongoDB
        now = datetime.utcnow()

        # Store contacts
        for person, data in contacts_map.items():
            await self.db.fireflies_contacts.update_one(
                {"user_id": user_id, "name": data["name"]},
                {
                    "$set": {
                        **data,
                        "user_id": user_id,
                        "updated_at": now,
                    },
                    "$setOnInsert": {"created_at": now},
                },
                upsert=True,
            )

        # Store meetings
        for meeting in meetings:
            await self.db.fireflies_meetings.update_one(
                {"user_id": user_id, "transcript_id": meeting["transcript_id"]},
                {
                    "$set": {
                        **meeting,
                        "user_id": user_id,
                        "updated_at": now,
                    },
                    "$setOnInsert": {"created_at": now},
                },
                upsert=True,
            )

        # Update sync timestamp
        await self.db.fireflies_connections.update_one(
            {"user_id": user_id},
            {"$set": {"last_synced_at": now, "transcript_count": len(all_transcripts)}},
        )

        return {
            "transcripts_synced": len(all_transcripts),
            "contacts_found": len(contacts_map),
        }

    async def get_user_contacts(self, user_id: str, sort_by: str = "meeting_count") -> list:
        """Get all contacts for a user, sorted by meeting frequency."""
        sort_field = "meeting_count" if sort_by == "meeting_count" else "last_meeting_date"
        contacts = await self.db.fireflies_contacts.find(
            {"user_id": user_id}
        ).sort(sort_field, -1).to_list(500)

        result = []
        for c in contacts:
            result.append({
                "id": str(c["_id"]),
                "name": c["name"],
                "emails": c.get("emails", []),
                "meeting_count": c.get("meeting_count", 0),
                "total_duration_seconds": c.get("total_duration_seconds", 0),
                "first_meeting_date": c.get("first_meeting_date"),
                "last_meeting_date": c.get("last_meeting_date"),
                "meeting_titles": c.get("meeting_titles", [])[:5],
                "word_count": c.get("word_count", 0),
            })
        return result

    async def get_contact_detail(self, user_id: str, contact_id: str) -> Optional[dict]:
        """Get detailed info for a single contact."""
        from bson import ObjectId
        contact = await self.db.fireflies_contacts.find_one({
            "_id": ObjectId(contact_id),
            "user_id": user_id,
        })
        if not contact:
            return None

        return {
            "id": str(contact["_id"]),
            "name": contact["name"],
            "emails": contact.get("emails", []),
            "meeting_count": contact.get("meeting_count", 0),
            "total_duration_seconds": contact.get("total_duration_seconds", 0),
            "first_meeting_date": contact.get("first_meeting_date"),
            "last_meeting_date": contact.get("last_meeting_date"),
            "meeting_titles": contact.get("meeting_titles", []),
            "word_count": contact.get("word_count", 0),
            "sample_sentences": contact.get("sample_sentences", []),
        }
