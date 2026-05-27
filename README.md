# live-avatar

PWA Q&A vocal : tu poses une question au micro, un avatar streamé via WebRTC répond en temps réel. Stack [HeyGen LiveAvatar](https://docs.liveavatar.com) FULL Mode + Next.js 16.

## Démarrage rapide

```bash
pnpm install
cp .env.local.example .env.local      # puis colle ta clé API LiveAvatar
pnpm dev
# → http://localhost:3000
```

API key à récupérer sur [app.liveavatar.com/developers](https://app.liveavatar.com/developers).

## Mode sandbox (par défaut)

`LIVEAVATAR_IS_SANDBOX=true` dans `.env.local` : zéro crédit consommé, avatar imposé (Wayne), session ~1 min. Parfait pour le dev.

Pour passer en prod, mettre `LIVEAVATAR_IS_SANDBOX=false` et choisir un avatar via [`GET /v1/avatars/public`](https://docs.liveavatar.com/api-reference/avatar/list-public-avatars).

## Architecture

```
Browser
  └── @heygen/liveavatar-web-sdk (WebRTC, voiceChat:true)
       LiveAvatarSession gère STT + TTS + rendu avatar

Backend Next.js
  └── /api/liveavatar-token
       proxy serveur : POST api.liveavatar.com/v1/sessions/token
       avec X-API-KEY (jamais exposée au client)
```

## Custom LLM (à venir)

Roadmap : wrapper FastAPI OpenAI-compat pour utiliser `claude -p` (Opus 4.7) comme moteur conversationnel, exposé en HTTPS via Cloudflare Tunnel, enregistré comme `llm_configuration_id` côté LiveAvatar. Voir [Custom LLM Integration](https://docs.liveavatar.com/docs/full-mode/custom-llm).
