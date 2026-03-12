export interface User {
  id: string;
  name: string;
  city?: string;
  current_role?: string;
  industries?: string[];
  intent?: string;
  open_to_intros: boolean;
  preferred_mode: string;
  created_at: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: 'user' | 'assistant';
  text: string;
  track?: string;
  is_voice: boolean;
  audio_duration?: number;
  has_audio_response: boolean;
  created_at: string;
}

export interface Intro {
  id: string;
  from_user_id: string;
  to_user_id: string;
  other_user: {
    name: string;
    city?: string;
    current_role?: string;
  };
  reason: string;
  status: 'pending' | 'accepted' | 'declined';
  created_at: string;
}

// Fireflies integration types
export interface FirefliesStatus {
  connected: boolean;
  fireflies_email?: string;
  fireflies_name?: string;
  num_transcripts?: number;
  transcript_count?: number;
  last_synced_at?: string;
  connected_at?: string;
}

export interface FirefliesContact {
  id: string;
  name: string;
  emails: string[];
  meeting_count: number;
  total_duration_seconds: number;
  first_meeting_date?: string;
  last_meeting_date?: string;
  meeting_titles: string[];
  word_count: number;
}

export interface ContactProfile {
  user_id: string;
  contact_id: string;
  contact_name: string;
  profile: {
    summary: string;
    likely_role: string;
    expertise_areas: string[];
    what_they_bring: string;
    conversation_topics: string[];
    communication_style: string;
    potential_intro_value: string;
    suggested_context_for_intro: string;
  };
  relationship_strength: {
    score: number;
    label: 'strong' | 'moderate' | 'light' | 'acquaintance';
    breakdown: {
      frequency: number;
      duration: number;
      engagement: number;
      recency: number;
    };
  };
  meeting_count: number;
  total_duration_seconds: number;
  generated_at: string;
}

export interface WarmIntroContext {
  intro_message: string;
  connection_reason: string;
  talking_points: string[];
}

export interface Analytics {
  total_users: number;
  active_users: number;
  total_conversations: number;
  total_messages: number;
  total_voice_messages: number;
  track_distribution: Record<string, number>;
  intros_suggested: number;
  intros_accepted: number;
  intros_declined: number;
  power_users: number;
}
