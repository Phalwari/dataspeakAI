import { API_BASE_URL } from "../../config/api";

export interface VoiceConfig {
  id: number;
  tenant_id: number;
  widget_key_id: number;
  enabled: boolean;
  web_voice_enabled: boolean;
  twilio_enabled: boolean;
  twilio_phone_number: string | null;
  forwarding_phone_number: string | null;
  greeting_text: string | null;
  voice_name: string;
}

export interface VoiceCallTurn {
  id: number;
  session_id: number;
  role: string;
  transcript_masked: string;
  citations_json?: Array<{ document_id?: number; filename?: string; score?: number }> | null;
  tool_calls_json?: Array<{ name?: string; args_keys?: string[] }> | null;
  grounding_status?: string | null;
  created_at: string;
}

export interface VoiceCallSession {
  id: number;
  tenant_id: number;
  widget_key_id: number | null;
  channel: string;
  provider_engine: string;
  external_call_sid?: string | null;
  caller_identifier_masked?: string | null;
  status: string;
  duration_seconds: number;
  summary_text?: string | null;
  started_at: string;
  ended_at?: string | null;
  turns?: VoiceCallTurn[] | null;
}

export interface SupportEscalationMessage {
  id: number;
  escalation_id: number;
  tenant_id: number;
  sender_role: string;
  sender_user_id?: number | null;
  content_masked: string;
  created_at: string;
  delivery_status?: string | null;
}

export interface SupportEscalation {
  id: number;
  tenant_id: number;
  voice_session_id?: number | null;
  widget_session_id?: string | null;
  external_thread_id?: string | null;
  channel: string;
  status: string;
  summary_text: string;
  assigned_user_id?: number | null;
  created_at: string;
  resolved_at?: string | null;
  messages?: SupportEscalationMessage[] | null;
}

function authHeaders(): HeadersInit {
  const token = localStorage.getItem("token") || "";
  return {
    "Content-Type": "application/json",
    Authorization: `Bearer ${token}`,
  };
}

export async function fetchVoiceConfigs(): Promise<VoiceConfig[]> {
  const res = await fetch(`${API_BASE_URL}/api/voice/config`, { headers: authHeaders() });
  if (!res.ok) throw new Error("Failed to load voice configurations");
  return res.json();
}

export async function upsertVoiceConfig(payload: {
  widget_key_id: number;
  enabled: boolean;
  web_voice_enabled: boolean;
  twilio_enabled: boolean;
  twilio_phone_number?: string | null;
  forwarding_phone_number?: string | null;
  greeting_text?: string | null;
  voice_name: string;
}): Promise<VoiceConfig> {
  const res = await fetch(`${API_BASE_URL}/api/voice/config`, {
    method: "PUT",
    headers: authHeaders(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error("Failed to save voice configuration");
  return res.json();
}

export async function fetchVoiceSessions(): Promise<VoiceCallSession[]> {
  const res = await fetch(`${API_BASE_URL}/api/voice/sessions`, { headers: authHeaders() });
  if (!res.ok) throw new Error("Failed to load voice call sessions");
  return res.json();
}

export async function fetchVoiceSessionDetail(sessionId: number): Promise<VoiceCallSession> {
  const res = await fetch(`${API_BASE_URL}/api/voice/sessions/${sessionId}`, { headers: authHeaders() });
  if (!res.ok) throw new Error("Failed to load voice session detail");
  return res.json();
}

export async function fetchEscalations(): Promise<SupportEscalation[]> {
  const res = await fetch(`${API_BASE_URL}/api/voice/escalations`, { headers: authHeaders() });
  if (!res.ok) throw new Error("Failed to load escalations");
  return res.json();
}

export async function replyToEscalation(escalationId: number, content: string): Promise<SupportEscalationMessage> {
  const res = await fetch(`${API_BASE_URL}/api/voice/escalations/${escalationId}/reply`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({ content }),
  });
  if (!res.ok) throw new Error("Failed to send reply");
  return res.json();
}

export async function resolveEscalation(escalationId: number): Promise<SupportEscalation> {
  const res = await fetch(`${API_BASE_URL}/api/voice/escalations/${escalationId}/resolve`, {
    method: "POST",
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error("Failed to resolve escalation");
  return res.json();
}

export async function promoteTurnToEval(turnId: number): Promise<{ ok: boolean; case_id: number }> {
  const res = await fetch(`${API_BASE_URL}/api/voice/turns/${turnId}/promote-eval`, {
    method: "POST",
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error("Failed to promote turn to evaluation");
  return res.json();
}

export async function sendTurnToKnowledgeGaps(turnId: number): Promise<{ id: number }> {
  const res = await fetch(`${API_BASE_URL}/api/voice/turns/${turnId}/send-to-gaps`, {
    method: "POST",
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error("Failed to send turn to knowledge gaps");
  return res.json();
}

export interface VoiceOption {
  id: string;
  label: string;
  gender: string;
  description: string;
}

/** Used when the voice list cannot be loaded; mirrors backend/services/voice/voices.py. */
export const FALLBACK_VOICES: VoiceOption[] = [
  { id: "en-US-AriaNeural", label: "Aria", gender: "female", description: "Warm and relaxed" },
  { id: "en-US-JennyNeural", label: "Jenny", gender: "female", description: "Clear and confident" },
  { id: "en-GB-SoniaNeural", label: "Sonia", gender: "female", description: "Young and friendly" },
  { id: "en-AU-NatashaNeural", label: "Natasha", gender: "female", description: "Bright and upbeat" },
  { id: "en-US-GuyNeural", label: "Guy", gender: "male", description: "Lively and upbeat" },
  { id: "en-US-DavisNeural", label: "Davis", gender: "male", description: "Calm and informative" },
  { id: "en-GB-RyanNeural", label: "Ryan", gender: "male", description: "Energetic and expressive" },
];

export async function fetchVoiceOptions(): Promise<VoiceOption[]> {
  const res = await fetch(`${API_BASE_URL}/api/voice/voices`, { headers: authHeaders() });
  if (!res.ok) throw new Error("Failed to load voices");
  return res.json();
}

/** A short spoken sample of `text` in the given voice, from the engine real calls use. */
export async function fetchVoicePreview(voiceName: string, text: string): Promise<Blob> {
  const res = await fetch(`${API_BASE_URL}/api/voice/preview`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({ voice_name: voiceName, text: text.slice(0, 200) }),
  });
  if (!res.ok) {
    let detail = "Could not play this voice. Try again.";
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      // keep the default message
    }
    throw new Error(detail);
  }
  return res.blob();
}

export interface VoiceTestCall {
  call_sid: string;
  status: string;
  to_masked: string;
}

/** Ask Twilio to ring `toNumber` and connect it to the AI agent of this widget. */
export async function placeVoiceTestCall(widgetKeyId: number, toNumber: string): Promise<VoiceTestCall> {
  const res = await fetch(`${API_BASE_URL}/api/voice/test-call`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({ widget_key_id: widgetKeyId, to_number: toNumber }),
  });
  if (!res.ok) {
    let detail = "Could not place the test call";
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      // keep the default message
    }
    throw new Error(detail);
  }
  return res.json();
}
