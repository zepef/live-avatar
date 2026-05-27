import { NextRequest, NextResponse } from "next/server";

const LIVEAVATAR_API = "https://api.liveavatar.com/v1/sessions/token";

const SANDBOX_AVATAR_ID = "dd73ea75-1218-4ef3-92ce-606d5f7fbc0a";
const DEFAULT_VOICE_ID = "de5574fc-009e-4a01-a881-9919ef8f5a0c";

export async function POST(req: NextRequest) {
  const apiKey = process.env.LIVEAVATAR_API_KEY;
  if (!apiKey) {
    return NextResponse.json(
      { error: "LIVEAVATAR_API_KEY missing in .env.local" },
      { status: 500 },
    );
  }

  const body = await req.json().catch(() => ({}));
  const isSandbox = body.isSandbox ?? process.env.LIVEAVATAR_IS_SANDBOX === "true";
  const avatarId =
    body.avatarId ?? process.env.LIVEAVATAR_AVATAR_ID ?? SANDBOX_AVATAR_ID;
  const voiceId =
    body.voiceId ?? process.env.LIVEAVATAR_VOICE_ID ?? DEFAULT_VOICE_ID;
  const language = body.language ?? process.env.LIVEAVATAR_LANGUAGE ?? "en";
  const llmConfigurationId =
    body.llmConfigurationId ?? process.env.LIVEAVATAR_LLM_CONFIG_ID ?? undefined;

  const payload: Record<string, unknown> = {
    mode: "FULL",
    is_sandbox: isSandbox,
    avatar_id: avatarId,
    avatar_persona: { voice_id: voiceId, language },
    interactivity_type: "CONVERSATIONAL",
  };
  if (llmConfigurationId) payload.llm_configuration_id = llmConfigurationId;

  const r = await fetch(LIVEAVATAR_API, {
    method: "POST",
    headers: { "X-API-KEY": apiKey, "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  const data = await r.json().catch(() => null);
  if (!r.ok || !data?.data?.session_token) {
    return NextResponse.json(
      { error: "LiveAvatar token creation failed", upstream: data, status: r.status },
      { status: r.status || 502 },
    );
  }

  return NextResponse.json({
    sessionToken: data.data.session_token,
    sessionId: data.data.session_id,
    isSandbox,
  });
}
