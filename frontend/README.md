The Argus app: one screen that listens with a HackRF, says in plain words what is on the air, raises an alert the moment something needs a look, and lets a local chat model explain it all. It is a Next.js UI on [assistant-ui](https://github.com/assistant-ui/assistant-ui), with a small LangGraph agent (`backend/agent.ts`) on Ollama.

## Getting started

1. Set up the pipeline's Python environment from the repository root (see the [root README](../README.md)):

   ```bash
   python3.12 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

   For the radio, `hackrf_transfer` must be on `PATH` (the `hackrf` package). Replay needs no radio.

2. Copy the env template:

   ```bash
   cp .env.example .env.local
   ```

   - Ollama must be running (`ollama serve`) with the model named in `OLLAMA_MODEL` already pulled. The default is `qwen2.5:14b`; `qwen3:4b-instruct` also works.
   - `PIPELINE_API_URL` is where the Argus service listens, `http://127.0.0.1:8000` by default.
   - `ARGUS_REPLAY_DIR` (in the shell that runs the service) picks the saved recordings for **Replay**. The default is `mod-classifier/captures/2026-12-02-room-night`.

3. Install and run the web app, the agent and the Argus service together:

   ```bash
   npm install
   npm run dev
   ```

   - `localhost:3000`: the app
   - `localhost:2024`: the LangGraph agent
   - `localhost:8000`: the Argus service (`pipeline/server.py`)

## Using it

1. Choose **Radio** (the HackRF) or **Replay** (saved recordings) at the top right. Replay shows a "Replay · saved recordings" badge, so it is never mistaken for live radio.
2. Press **Listen**. Argus visits 12 frequencies in turn (FM, 433 and 915 MHz, cellular, Bluetooth advertising, Wi-Fi at 2.4 and 5 GHz), about one pass every 3 to 4 seconds. Receive only.
3. Read the screen from the top:
   - **Alerts** come first. "Nothing unusual so far" means none. Each alert gives the time it was first detected, the frequency, why it stands out, and what to check next. **Ask** sends it to the chat. An alert that has not been seen for 5 passes is shown as cleared.
   - **What each frequency hears** lists every frequency, its spectrum, and the label heard most over the last 5 passes (for example "Wi-Fi 4/5"). A green dot marks a steady label, one heard in most passes. Under it is how sure the model was, and "rule: …" when the hand-written reference check agrees on a type.
   - **The chat** answers only from what Argus has heard. The answers are grounded in the summary built by `pipeline/live_context.py`.
4. **Show example alert** (or **Shift+A**) adds a made-up alert, labelled "Example · simulated, not from the radio", to show what an alert looks like. It stays in the browser: the chat never sees it.

Alert rules live in `pipeline/live_alerts.py`. An alert never says "hostile": the classifier names a signal type and cannot judge intent.

## Layout

```
app/assistant.tsx          the screen: header, alerts and stops on the left, chat on the right
app/globals.css            design-system colours (dark slate; hue only for live, selection and alerts)
app/api/pipeline/          proxy to the Argus service
app/api/[..._path]/        proxy to the LangGraph server
backend/agent.ts           the chat agent: reads GET /context on every turn
components/live-header.tsx Listen / Stop, Radio / Replay, status
components/alert-feed.tsx  alerts, the example alert, Ask
components/stop-list.tsx   one row per frequency with its spectrum and label
hooks/use-live.ts          polls GET /live (every 0.75 s while listening) and starts and stops listening
lib/signals.ts             types, plain names ("wifi" -> "Wi-Fi") and formatting (tests next to it)
lib/example-alert.ts       the made-up demo alert
```

`npm test` runs `lib/*.test.ts`. `npx oxlint` is what CI runs.

## Deployment security

The bundled proxy rejects browser requests marked same-site or cross-site, so the local app works without exposing `LANGCHAIN_API_KEY` to the client. Request-context checks are not user authentication. Before deploying with a cloud API key, require your application session in `app/api/[..._path]/route.ts` and apply a durable rate limit.
