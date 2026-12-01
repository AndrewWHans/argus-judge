This is the [assistant-ui](https://github.com/assistant-ui/assistant-ui) starter project for LangGraph. It ships a minimal Ollama-backed agent (`backend/agent.ts`) plus a Next.js chat UI that streams from it.

## Getting Started

1. Set up the pipeline's Python environment, from the repository root (see the [root README](../README.md)):

   ```bash
   python3.12 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

   The Laya service loads the fine-tuned checkpoint from `models/laya-rf-modes` in the repository root. **Run Laya** fails with a message naming that path when the folder is missing.

2. Copy the env template:

   ```bash
   cp .env.example .env.local
   ```

   Required:
   - Ollama running locally (`ollama serve`), with the model from `OLLAMA_MODEL` already pulled. Defaults to `qwen2.5:14b` at `http://127.0.0.1:11434`. Use the same model the pipeline loads: it keeps that one in GPU memory, and a small GPU cannot hold a second.

   Optional:
   - `OLLAMA_HOST` / `OLLAMA_MODEL` — override the local server or model id
   - `OLLAMA_NUM_CTX` — a larger context window for the chat
   - `PIPELINE_API_URL` — where the Laya service listens, `http://127.0.0.1:8000` by default
   - `LANGSMITH_TRACING` / `LANGSMITH_API_KEY` / `LANGSMITH_PROJECT` — tracing
   - `LANGCHAIN_API_KEY` — only needed when pointing `LANGGRAPH_API_URL` at LangGraph Platform (cloud)

3. Install deps and run the web app, the LangGraph backend and the Laya service together:

   ```bash
   npm install
   npm run dev
   ```

   - `localhost:3000` — Next.js app
   - `localhost:2024` — LangGraph dev server (serves the `agent` graph)
   - `localhost:8000` — Laya service (`pipeline/server.py`)

   Run them individually with `npm run dev:frontend`, `npm run dev:backend` and `npm run dev:pipeline`.

## Using it

The first screen asks **Who's using Argus?** (a demo sign-in: no account, nothing leaves the computer). Pick **Military site survey** or **Commercial ship**, then answer that role's setup questions from `data/context/user_profiles.json` (served by `GET /profiles`), such as region, flag state and phone numbers. Every answer is optional, and a line under each says what it changes: **Site type** and **Region** / **Sea area** pick the site profile and frequency list (see [data/context/README.md](../data/context/README.md#what-the-sign-in-answers-change)); phone numbers and the flag fill in the review cards' contacts; ship name, flag and "Where are you?" go on the copied report. Only the site type and region go with a scan; changing them clears a result checked under the old ones. The choice and answers are saved in the browser (`hooks/use-profile.ts`), sent only to the local Laya service, and kept per role so **Switch role**, at the top of the Library, is quick. The role goes with every scan: a ship's site check also expects marine radio, AIS and ship satellite bands. Switching to a role other than the one the current result was checked for clears that result.

The quickest way in is **Scan the area** on the front page: it plays a built-in scene (`SCENES` in `pipeline/server.py`): **Campus sample** (17 sample campus signals), or one of Andrew's illustrative scenarios, **Normal day**, **Drone nearby** and **Jamming** (see [data/scenes/README.md](../data/scenes/README.md)). The scene is picked in **Demo controls**, a collapsible section at the bottom of the Library, or with **Shift+D** from anywhere (handy when the Library is hidden for a recording); the choice is remembered in the browser. The main screen has no picker, only a small **Demo data** badge whose tooltip names the scenario. It plays the scene through the signal pipeline while Laya and the site check run, then shows the site report. A badge says it is demo data, not a live radio. The Scan page is always what opens: after a reload it does not jump to an earlier result, but offers a **See last result** link. The pipeline view stays on screen for at least one full pass, about 12 seconds (`SCAN_MIN_MS` in `hooks/use-analysis.ts`), even when the result is quicker. To demo a real capture, point the scene's `data` at a file made with `python -m pipeline.ingest`.

During a scan the **pipeline view** (`components/pipeline-view.tsx`) shows seven stages in a row: Listen, Detect, Measure, Classify, Check site, Decide, Act, each with a running count of the signals that reached it. Each signal goes through them in turn; the current stage is highlighted and finished ones get a check. The panel below shows that signal's real result at that stage: its band and sample rate; that a burst was found and how far above the noise; width, time on the air, hopping and pulse interval; the classifier's top 3 classes against the "not sure" line; the site check (the judge is "not connected yet" until Andrew's lands); the verdict (the site check alone, until the combined verdict lands) and the playbook match; and finally the review card. Values a scene does not have, such as a sample rate or class probabilities in the demo files, say "not measured" rather than being made up. Click a stage to look at that step, or a signal in the **Heard so far** list underneath (colored by the site check, named as a likely match such as "Possible drone") to open it; **Follow live** goes back. The traces come from `POST /scene` (`pipeline/trace.py`), which runs the site check and builds the cards up front, with plain rules and no GPU; the body carries the sign-in answers, so the cards show the user's own contacts. `lib/pipeline-trace.ts` holds the trace shape and the replay timeline, so a live trace can drive the same view later. With reduced motion turned on in the system settings, there is no replay: every stage is done at once.

The scan page and the site report show where the sensor is: "Location: <site> (<lat>, <lon>) · from site profile". It always comes from the site profile (`GET /scene` and the result's `provenance`), never from the browser's location, which can go online. If any signal is on GPS, a warning says the location may be unreliable. Packets carry the same location, its source and the warning.

The globe button at the top right switches the scan page, the site report and the chat between **English, Español and Français**. The choice is kept in the browser. Fixed text is translated from a dictionary in `lib/i18n.ts`, with no online service. The chat model is told the language through the run config (`configurable.language`, read in `backend/agent.ts`) and keeps all its guardrails. The detailed reason and "Next" text from `data/context/bands.csv` stay in English for now, and the report says so.

To use your own files instead:

1. In the Library, open **Knowledge** and add a Laya questions file, such as `data/data-full.json`.
2. Open **Data** and add observations, such as `data/observations-full.jsonl`. JSON lists and one-object-per-line files both work.
3. Each file is checked as it is added. One that is not valid JSON, or sits in the wrong tab, says so under its name and cannot be picked.
4. Press **Run Laya**. Chat is paused while Laya has the GPU. Only the first 100 rows of the data file are classified. Asking the chat to analyze the remaining rows, or a different number, runs Laya on that slice and summarizes it.
5. When the Library shows **Active**, ask the chat about the result. It answers from Laya's output only, and says so when the answer is not there.

On the report card, tap a signal that needs a closer look or is unknown (open its tile first) to see its **review card** (`components/review-card.tsx`, from `POST /review`). It reads top to bottom in the playbook's order: title, urgency (red **Act now**, amber **Check soon**, blue **Log it**), what Argus detected, numbered steps, what it looks like as chips, who to call with tap-to-call and email links ("not set up yet" for a phone left blank at sign-in), what to tell them with a **Copy report** button that copies a prefilled report, what not to do, why it matters, and why Argus flagged it. The card appears at once as the playbook wrote it; the local chat model then may reword the "detected" sentence and the report (never the steps, contacts or urgency), and the card says so if it did. If the model is busy, offline or slower than `ARGUS_POLISH_TIMEOUT_S`, the playbook text stays. An opened packet's report has no review cards, because the Laya service does not hold its signals.

Above the chat, a **site report** shows the site check at a glance: one verdict (normal / mostly normal / needs a closer look), a red-yellow-green bar, what is in the air in everyday words, the signals to look at first with what to check next, and follow-up questions built from the result. It is computed by the Laya service (`build_site_report` in `pipeline/context.py`), not by the chat model, so it appears as soon as a run finishes and always matches the numbers.

**Package for HQ**, on the report card, saves the result as one file, `argus-packet-<site>-<date-time>.json`, so it can be carried offline (USB stick, shared drive) for further analysis. It holds the site and its coordinates, where the data came from (the demo badge for the built-in scene, so demo data is never mistaken for a real recording), the versions of the band table, site profile and model, the verdict, the counts and every signal with its reason and what to check next, worst first. A sha256 fingerprint of the contents is added; its first 8 characters show on screen. At HQ, **Open a packet** on the front page checks the fingerprint and shows the same report card under a banner naming the packet, when it was made and where. A packet whose contents were changed after it was made is refused. The fingerprint catches accidental or casual changes; it is not a signature, so it cannot prove who made the packet. Opening a packet is view-only: it does not replace this computer's result, and the chat keeps answering about that. Making and opening packets happens entirely in the browser (`lib/packet.ts`, tested with `npm test`); nothing is sent anywhere.

**Clear**, or removing a file the result came from, drops the result. It otherwise survives a page reload, until the Laya service restarts.

## Project layout

```
app/                    Next.js App Router pages
app/api/[..._path]/     proxy to the LangGraph server
app/api/pipeline/       proxy to the Laya service
backend/agent.ts        LangGraph graph exported as `graph`
components/library.tsx  file upload, checks and the Run control
components/site-report.tsx  the site report card above the chat
components/sign-in.tsx      the first screen: "Who's using Argus?" and the role's setup questions
components/review-card.tsx  what to do about one flagged signal: steps, contacts, Copy report
hooks/use-profile.ts    the signed-in role, saved in the browser
lib/review.ts           review card and profile types, tel: links (tests next to it)
components/scan-hero.tsx    the front page: Scan button, pipeline view and Heard so far
components/pipeline-view.tsx  the seven pipeline stages and the current signal's result at each
lib/pipeline-trace.ts   the pipeline trace shape and replay timeline (tests next to it)
components/language-menu.tsx  the language button, and passing the language to the chat
hooks/use-analysis.ts   run state shared by the Library and the chat
lib/i18n.ts             English, Spanish and French text for the scan page and site report
lib/packet.ts           the field-to-HQ packet: build, fingerprint, open, check (tests next to it)
components/packet.tsx   Package for HQ, Open a packet, and the opened packet view
langgraph.json          LangGraph CLI config (graph id, node version, env file)
```

`app/assistant.tsx` builds the runtime with `useStreamRuntime({ assistantId, apiUrl })` from `@assistant-ui/react-langchain`, which wraps `useStream` from `@langchain/react`. It uses the websocket transport: over SSE, replies never arrive in Firefox.

On every turn `backend/agent.ts` reads the current result from the Laya service and puts it in the system prompt, so a new run is picked up by the next message.

## Deployment security

The bundled proxy rejects browser requests marked same-site or cross-site so the local starter works without exposing `LANGCHAIN_API_KEY` to the client. For clients without Fetch Metadata, reverse proxies must preserve the public scheme and host in the request URL for the `Origin` fallback. Request-context checks are not user authentication. Before deploying with a cloud API key, require your application session in `app/api/[..._path]/route.ts` and apply a durable rate limit.
