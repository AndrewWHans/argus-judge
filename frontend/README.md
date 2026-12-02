The Argus app: it listens with a HackRF (or plays saved recordings, demo scenes and your own files), says what needs doing in plain words, ordered by risk, shows the live spectrum in detail for technical users, says how far to trust the classifier, and opens a local chat that explains it all. It is a Next.js UI on [assistant-ui](https://github.com/assistant-ui/assistant-ui), with a small LangGraph agent (`backend/agent.ts`) on Ollama.

José Lima built the first version (chat app and agent). Diana Lara built the sign-in, Overview, review cards, Scan and Data pages and the combined app; Gabriel Marques built the live monitor (RF expert page). Details per file in [team.md](../documentation/team.md).

## Getting started

1. Set up the pipeline's Python environment from the repository root (see the [root README](../README.md)):

   ```bash
   python3.12 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

   For the radio, `hackrf_transfer` must be on `PATH` (the `hackrf` package). Replay, demo scenes and recordings need no radio.

2. Copy the env template:

   ```bash
   cp .env.example .env.local
   ```

   - Ollama must be running (`ollama serve`) with the model named in `OLLAMA_MODEL` already pulled. The default is `qwen3:4b-instruct`.
   - `PIPELINE_API_URL` is where the Argus service listens, `http://127.0.0.1:8000` by default.
   - In the shell that runs the service: `ARGUS_REPLAY_DIR` picks the saved recordings for **Replay** (default `mod-classifier/captures/2026-12-02-room-night`); `ARGUS_SCAN_PACE` how long a demo scan plays (18 s); `ARGUS_POLISH=1` lets the chat model reword review cards (off by default).

3. Install and run the web app, the agent and the Argus service together:

   ```bash
   npm install
   npm run dev
   ```

   - `localhost:3000`: the app
   - `localhost:2024`: the LangGraph agent
   - `localhost:8000`: the Argus service (`pipeline/server.py`)

   Run them one by one with `npm run dev:frontend`, `npm run dev:backend` and `npm run dev:pipeline`.

## Sign-in and roles

The first screen (logo only) asks **Who's using Argus?**: a demo sign-in, no account, nothing leaves the computer. The roles come from `data/context/user_profiles.json` (`GET /profiles`), in this order: **Commercial ship** (the entry point the team chose), **Military site survey**, and **RF expert** for technical analysts. RF expert lands on the RF expert page; the others on the Overview.

**Set up for your team** is a short form (`components/sign-in.tsx`): the role as a chip with **Change**, the fields in sections ("Your ship", "Where you are", "Who to call"...), each marked "(optional)" with a one-line hint saying what it changes, phone fields with a format example, and a live preview of who the review cards will call ("Your cards will call: Officer of the watch → CSO → UKMTO", from `POST /contacts`; a blank phone shows "not set up yet"). **Save and start** keeps the answers; **Skip for now** goes on without them. Answers are saved in this browser (`hooks/use-profile.ts`) and sent only to the local service. Site type and region pick the site profile and frequency list (see [data/context/README.md](../data/context/README.md#what-the-sign-in-answers-change)); phone numbers never go with a scan.

`/?fresh=1` starts at sign-in with nothing saved, for a clean demo.

## Navigation

Every page but sign-in has a bar at the top (`components/nav-bar.tsx`): the eagle and **ARGUS** (back to the Overview), three links with the current one highlighted, then a live status (**Live · HackRF** while the radio receives, **Recording** while replaying, **No sensor** otherwise), the language menu (English, Español, Français) and the role chip (**Edit setup**, **Switch role**, **Sign out**). On a narrow screen the links fold into a menu button. The pages follow the URL:

| Page | URL | What |
|---|---|---|
| **Overview** | `/` | The executive view |
| **RF expert** | `/?view=rf` | Gabriel's live monitor: "Live signals in detail, for technical users." |
| **Reliability and data** | `/?view=data` | "Can you trust Argus here, and where did its data come from?" |

The chat panel, live polling (`components/live-sync.tsx`), the auto-explain, the hidden demo controls and the demo badge are shared by every page (`components/app-shell.tsx`).

## Overview

`components/overview.tsx`. A line under the title says where (ship name or site), the sea area or region, the mode, how long Argus has been listening, and how many signals. **Listen live** starts the radio (or Replay, if picked on the RF expert page); **Chat** opens the chat.

The report is ordered by risk (`components/site-report.tsx`, from `pipeline/risk.py`): a headline, then **Act now**, **Check soon**, **Log it** and **Normal here** with their counts (an empty level is hidden, except Normal here), over a colour bar of the same counts, and a compact frequency strip (dots only, labels on hover). While the radio listens it is fed live from `GET /live` (`pipeline/live_risk.py`) and updates as signals arrive; otherwise it comes from the last scan or recording. Each Act now and Check soon row (identical signals grouped, such as "Possible drone links at 5.78 and 5.92 GHz") has a plain line, the rough distance from signal strength when the radio measured one ("About 8 m"), and the first step of its card; **Next steps** opens the full review card in place (`components/review-card.tsx`, `POST /review`): what Argus detected, numbered steps, what it looks like, who to call with tap-to-call and email links, what to tell them with **Copy report**, and what not to do. Under the summary: "Direction: not yet. Rough distance only, from signal strength." Argus never implies a direction it does not have.

**Authorised devices.** A list of known devices added with **Add data** is the ship's or site's authorised list. A Wi-Fi or Bluetooth device not on it is "Not on the ship's list" (or the site's): Check soon, Act now once it has stayed more than 10 minutes. Wi-Fi counts only when Gabriel's Wi-Fi frame detection confirms it, since the Wi-Fi rule can fire on noise. A network name or maker that matches Starlink or SpaceX adds "It looks like a Starlink router."

**Without the radio.** **Start scan** plays a built-in scene (picked with **Shift+D**; the backup if the HackRF fails), and **Use a recording instead** scans your file: a data file from `python -m pipeline.ingest` or an rtl_power / hackrf_sweep CSV, optionally with a Laya questions file or a list of known emitters (`components/added-files.tsx`). The same panel opens a packet sent from the field. A scan shows the slim frequency strip (each dot appears with its signal; the newest carries the only label, such as "Possible drone · 5.78 GHz"; clicking a dot highlights it in **Heard so far**), the seven pipeline stages with "k of N" and a progress bar (`components/pipeline-view.tsx`), the growing **What Argus is thinking** log and **Heard so far** (`components/scan-hero.tsx`, paced by `lib/scan-flow.ts`). After the scan: **Replay the scan**, the step strip and the full scan log.

On the report, **Add data** adds recordings or a known-devices list and **Scan again with them**; **Package for HQ** saves a fingerprinted file that starts with the same risk-ordered summary, then the plain-English findings and the scan log (`lib/packet.ts`).

## RF expert

Gabriel's live monitor (`components/monitor/monitor.tsx`), for technical users:

1. **Controls.** Choose **Radio** (the HackRF) or **Replay** (saved recordings), then press **Listen**. The status shows "Listening" or "Replaying" and how long it has run. **Chat** opens the chat.
2. **Banner.** The first critical alert not yet acknowledged, with its frequency, how long ago it started, and why it matters. **Acknowledge** hides it from the banner but keeps it in the list; **Ask Argus** opens the chat with the question.
3. **Around you.** What was heard, as plain device cards.
4. **Spectrum.** All 12 stops side by side, each a 20 MHz slice: the latest trace, a dashed max hold (**Reset hold** clears it), the noise line at 0 dB, a tick per signal heard, and a red shade on slices with an active alert. Click a slice to zoom; **← All** goes back.
5. **Technical details**, folded away: the waterfall (one row per round, newest on top; the service keeps the last 80 rounds), what each frequency hears (the label heard most over the last 5 rounds, how sure the model was, and the rule's reference), the receiver (serial, firmware, sample rate and gain, or why it cannot be found), and **Show example alert** (or **Shift+A**), a made-up alert labelled "Example · simulated" that never reaches the chat.

The alert rules live in `pipeline/live_alerts.py`. An alert never says "hostile": the classifier names a signal type and cannot judge intent.

**Direction (simulation).** With Juan Maddela's simulation running (`python -m sim.field_demo` in `direction-sim/`), the RF expert page shows a **Direction (simulation)** panel (`components/direction-panel.tsx`, `GET /direction` every 2 s): a compass rose with you at the centre, each drone at its bearing and distance band, arrows toward you (getting closer) or outward (moving away), and how each was located, under the banner "Simulated squad gear: emulated sensors with assumed performance. Not live data." On the Overview, matching drone rows gain the direction and trend ("NE · about 600 m · getting closer"), tagged *simulated*, and the first step the playbook's rules pick. When the simulation is off, the panel says how to start it and nothing else changes.

**Find the device (ships).** A ship's card for a live device not on the list adds a guided walk: watch the live signal strength (Gabriel's `level_db`, `GET /live`) as you walk; stronger means closer. The card shows the level and how it changed since the walk started. It uses the radio, not the simulation.

## Reliability and data

`components/data-page.tsx`. **Air View** reads the current report (live, or the last scan): the verdict, the counts, every signal with its band and frequency, what the normal signals are, and the bands to watch here for the signed-in role (`GET /bands`). Then the reliability assessment and data sources check for the classifier the demo uses, Gabriel's room-trained model (`components/backend-view.tsx`, `GET /model-health`): its lab scores clean and with noise and its confidence threshold; per signal type a reliability tier, lab scores with their test counts, results at places it never trained on, what it is most often taken for, and the radio; each place worst first; the radio (HackRF One at 20 MS/s; other radios untested); the data sources (lab recordings and room recordings, real, team-recorded; no cellular IQ is stored); the known gaps; and a short note on the previous model, Odon's wave-5 classifiers. **Download table (CSV)** and **Download full report (JSON)** save it. Every number comes from `scripts/build_classifier_reliability.py`, which reads Gabriel's `models/signal-classifier/meta.json` and the result tables in `finetune/README.md`.

## Chat

A panel on the right (`components/chat-panel.tsx`); listening keeps running underneath. The expand button makes it full screen, and Esc closes it; the conversation is kept while it is closed. It answers only from what Argus has heard or scanned: `GET /context` (`pipeline/live_context.py` and the risk summary while listening, `pipeline/context.py` for a scan). After the first round of a session it explains by itself (`components/monitor/auto-explain.tsx`).

## Layout

```
app/page.tsx                    the app shell
components/app-shell.tsx        sign-in, navigation bar, the three pages, shared chat and polling
components/nav-bar.tsx          logo, page links, live status, language and role
components/overview.tsx         the executive view
components/monitor/             Gabriel's live monitor (RF expert page):
  monitor.tsx                     the page: panels, device, alerts, panorama, waterfall
  status-hero.tsx                 the one-line verdict: idle, clear, warning or critical
  around-you.tsx                  one card per kind of signal heard steadily
  alerts.tsx                      the alert list, each with an Ask button for the chat
  spectrum-panorama.tsx           the spectrum of one stop, dB above the noise floor
  waterfall.tsx                   the spectrum over time, sharing the panorama's axis
  device-card.tsx                 the HackRF in use (serial, firmware, rate, gain)
  auto-explain.tsx                the chat speaks up after the first round and on critical alerts
components/direction-panel.tsx  direction to each drone, from Juan Maddela's simulation
components/stop-list.tsx        one row per stop: its spectrum and steadiest label; click to zoom
components/data-page.tsx        Reliability and data: Air View, then backend-view.tsx
components/sign-in.tsx          Who's using Argus? and Set up for your team
components/role-menu.tsx        the role chip: Edit setup, Switch role, Sign out
components/language-menu.tsx    the globe button: English, Spanish, French
components/location-line.tsx    the site's location, with a warning when a signal sits on GPS
components/demo-controls.tsx    which demo scene Start scan plays (also Shift+D)
components/site-report.tsx      the risk-ordered report, rows with Next steps, scan strip, browse by type
components/review-card.tsx      one review card: steps, contacts, Copy report
components/scan-hero.tsx        a scan as it happens: frequency strip, pipeline stages, log, Heard so far
components/frequency-strip.tsx  the slim 100 MHz to 6 GHz strip
components/added-files.tsx      Use a recording instead, Add data, the shared file list
components/packet.tsx           Package for HQ, Open a packet
components/live-sync.tsx        polls GET /live on every page; tells the service who is listening
components/chat-panel.tsx       chat runtime, side panel, useAsk()
backend/agent.ts                the LangGraph chat agent (port 2024)
app/api/[..._path]/route.ts     proxy to the agent (see Deployment security)
hooks/use-live.ts               the live snapshot, hold, history, zoom, alerts
hooks/use-analysis.ts           scans, added files and the scan source
hooks/use-current-report.ts     the report the pages show: live or the last scan
hooks/use-profile.ts            the signed-in role and its answers
hooks/use-view.ts               which page, from the URL
hooks/use-chat-panel.ts         chat panel closed, open or expanded, and the unread dot
hooks/use-direction.ts          polls GET /direction
hooks/use-element-size.ts       an element's size, for the charts
lib/view-url.ts                 page <-> URL, ?fresh=1 (tested)
lib/frequency-strip.ts          strip positions and ticks (tested)
lib/risk.ts                     risk levels, headline, log sentences (tested)
lib/scan-flow.ts                scan pacing (tested)
lib/backend-view.ts             reliability types and the CSV (tested)
lib/packet.ts                   the packet (tested)
lib/signals.ts, lib/panorama.ts live types and spectrum maths (tested)
lib/summary.ts                  the monitor's verdict and kinds of signal, in plain words (tested)
lib/example-alert.ts            a made-up alert for the demo, never sent to the server
lib/direction.ts                direction types and helpers (tested)
lib/review.ts                   roles and review card types (tested)
lib/pipeline-trace.ts           the seven-stage trace and its timeline (tested)
lib/air-view.ts                 Air View helpers (tested)
lib/level-style.ts              a risk level's colour, likely name and frequency
lib/laya-files.ts               what an added file is: recording, questions or emitters (tested)
lib/request-context.ts          the proxy's same-site check
lib/i18n.ts                     English, Spanish and French
```

`npm test` runs `lib/*.test.ts`. `npx oxlint` is what CI runs.

## Deployment security

The bundled proxy rejects browser requests marked same-site or cross-site, so the local app works without exposing `LANGCHAIN_API_KEY` to the client. Request-context checks are not user authentication. Before deploying with a cloud API key, require your application session in `app/api/[..._path]/route.ts` and apply a durable rate limit.
