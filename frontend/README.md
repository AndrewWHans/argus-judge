The Argus app: a signal monitor that listens with a HackRF, shows what is on the air as it is captured, flags the most immediate danger, shows the receiver, and opens a local chat that explains it all. It is a Next.js UI on [assistant-ui](https://github.com/assistant-ui/assistant-ui), with a small LangGraph agent (`backend/agent.ts`) on Ollama.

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

   - Ollama must be running (`ollama serve`) with the model named in `OLLAMA_MODEL` already pulled. The default is `qwen3:4b-instruct`.
   - `PIPELINE_API_URL` is where the Argus service listens, `http://127.0.0.1:8000` by default.
   - `ARGUS_REPLAY_DIR` (in the shell that runs the service) picks the saved recordings for **Replay**. The default is `mod-classifier/captures/2026-12-02-room-night`.

3. Install and run the web app, the agent and the Argus service together:

   ```bash
   npm install
   npm run dev
   ```

   - `localhost:3000`: the app
   - `localhost:2024`: the LangGraph agent
   - `localhost:8000`: the Argus service (`pipeline/## Using it

The page is the **signal monitor**:

1. **Header.** Choose **Radio** (the HackRF) or **Replay** (saved recordings), then press **Listen**. The status shows "Listening" or "Replaying" and how long it has run. **Chat** opens the chat.
2. **Banner.** The first critical alert not yet acknowledged, with its frequency, how long ago it started, and why it matters. **Acknowledge** hides it from the banner but keeps it in the list; **Ask Argus** opens the chat with the question.
3. **Tiles.** Listening time, rounds (one round is a visit to all 12 frequencies), how many kinds of signal were heard, and alerts.
4. **Spectrum.** All 12 stops side by side, each a 20 MHz slice. It shows the latest trace, a dashed max hold (**Reset hold** clears it), the noise line at 0 dB, a tick per signal heard, and a red shade on slices with an active alert. The stop being recorded has a blue outline. Hover reads out the stop, the frequency and the level. Click a slice (or a row below) to zoom into it; **← All stops** goes back.
5. **Waterfall.** One row per round, newest on top, under the same axis. A round takes about 3.5 s on replay and about 13 s on the radio, because the HackRF restarts at every frequency. The service keeps the last 80 rounds, so a reloaded page starts with them.
6. **What each frequency hears.** The label heard most over the last 5 rounds (for example "Wi-Fi 4/5"; a green dot when it is steady), how sure the model was, and the hand-written rule's reference.
7. **Receiver.** The HackRF's serial, firmware, sample rate and gain, or why it cannot be found ("No HackRF found. Check the USB cable"). It is probed every 5 s while idle and never while listening. On replay it shows the folder and how many recordings it holds.
8. **Alerts.** Every alert, critical first. **Show example alert** (or **Shift+A**) adds a made-up one, labelled "Example · simulated", to show what an alert looks like. It stays in the browser: the chat never sees it.
9. **Chat.** A panel on the right; the capture keeps running underneath. The expand button makes it full screen, and Esc closes it. The conversation is kept while it is closed. It answers only from what Argus has heard (`pipeline/live_context.py`).

The alert rules live in `pipeline/live_alerts.py`. An alert never says "hostile": the classifier names a signal type and cannot judge intent.

## Layout

```
app/page.tsx                          the monitor
app/globals.css                       design-system colours (dark slate; hue only for live, selection, warning and critical)
app/api/pipeline/                     proxy to the Argus service
app/api/[..._path]/                   proxy to the LangGraph server
backend/agent.ts                      the chat agent: reads GET /context on every turn
components/monitor/monitor.tsx        page layout, header, polling
components/monitor/spectrum-panorama.tsx  the 12-slice spectrum, hover, zoom
components/monitor/waterfall.tsx      canvas waterfall from the per-stop history
components/monitor/alerts.tsx         banner, list, Shift+A example
components/monitor/device-card.tsx    the receiver
components/monitor/capture-stats.tsx  the four tiles
components/stop-list.tsx              what each frequency hears
components/chat-panel.tsx             chat runtime, side panel, useAsk()
hooks/use-live.ts                     polls GET /live; hold, history, zoom, acknowledgements, device
hooks/use-chat-panel.ts               open / expanded
lib/panorama.ts                       slice and frequency <-> pixel mapping (tested)
lib/signals.ts                        types, plain names, formatting (tested)

The first screen asks **Who's using Argus?** (a demo sign-in: no account, nothing leaves the computer). Pick **Military site survey** or **Commercial ship**, then answer that role's setup questions from `data/context/user_profiles.json` (served by `GET /profiles`), such as region, flag state and phone numbers. Every answer is optional, and a line under each says what it changes: **Site type** and **Region** / **Sea area** pick the site profile and frequency list (see [data/context/README.md](../data/context/README.md#what-the-sign-in-answers-change)); phone numbers and the flag fill in the review cards' contacts; ship name, flag and "Where are you?" go on the copied report. Only the site type and region go with a scan; changing them clears a result checked under the old ones. The setup is a short form (`components/sign-in.tsx`): the chosen role as a chip with **Change**, the fields grouped in sections from `setup_sections` (such as "Where you're working" and "Who to call"), each marked "(optional)" with a one-line hint, phone fields with a format example, and a live preview of who the review cards will call ("Your cards will call: Team leader → S6", from `POST /contacts`; a blank phone shows "not set up yet"). **Save and start** keeps the answers; **Skip for now** goes on without them. The choice and answers are saved in the browser (`hooks/use-profile.ts`), sent only to the local Laya service, and kept per role. The role chip at the top right (`components/role-menu.tsx`) offers **Switch role** and **Edit setup**. The role goes with every scan: a ship's site check also expects marine radio, AIS and ship satellite bands. Switching to a role other than the one the current result was checked for clears that result.

The quickest way in is **Scan the area** on the front page: it plays a built-in scene (`SCENES` in `pipeline/server.py`): **Campus sample** (17 sample campus signals), or one of Andrew's illustrative scenarios, **Normal day**, **Drone nearby** and **Jamming** (see [data/scenes/README.md](../data/scenes/README.md)). The scene is picked with **Shift+D** from anywhere, which opens the demo controls; the choice is remembered in the browser. The main screen has no picker, only a small **Demo data** badge whose tooltip names the scenario. It plays the scene through the signal pipeline while Laya and the site check run, then shows the site report. A badge says it is demo data, not a live radio. The Scan page is always what opens: after a reload it does not jump to an earlier result, but offers a **See last result** link. The scan view stays on screen until its log has finished, about 15 to 25 seconds for a demo scene, even when the result is quicker. To demo a real capture, point the scene's `data` at a file made with `python -m pipeline.ingest`.

During a scan, seven stages sit in a row (`components/pipeline-view.tsx`): Listen, Detect, Measure, Classify, Check site, Decide, Act. Each shows how many signals it has processed ("5 of 17") with a thin progress bar; the signals flow through them together, later stages a little behind, and a finished stage turns green with a check. Below, two panels: **What Argus is thinking**, a log that only ever grows during a scan, one plain sentence at a time (how many bursts were found, what the largest group looks like, the notable signals such as drone-like hopping with the classifier's confidence or anything in the GPS band, each time the cautious rule made a verdict stricter, and a closing summary with counts); and **Heard so far · k of N**, each signal added on top once it is through the pipeline, with its level's colour, a plain name and its frequency. The sentences and levels come from `POST /scene` (`pipeline/risk.py`, the same summary the report shows) and are written in the chosen language from keys in `lib/i18n.ts`. A demo scan is spread over `ARGUS_SCAN_PACE` seconds (18 by default) and each sentence stays the newest for at least 1.5 s (`lib/scan-flow.ts`, tested). **Replay the scan**, on the report, plays it again without running Laya. With reduced motion turned on, nothing fades or spins; the content and timing are the same.

The scan page and the site report show where the sensor is: "Location: <site> (<lat>, <lon>) · from site profile". It always comes from the site profile (`GET /scene` and the result's `provenance`), never from the browser's location, which can go online. If any signal is on GPS, a warning says the location may be unreliable. Packets carry the same location, its source and the warning.

The globe button at the top right switches the scan page, the site report and the chat between **English, Español and Français**. The choice is kept in the browser. Fixed text is translated from a dictionary in `lib/i18n.ts`, with no online service. The chat model is told the language through the run config (`configurable.language`, read in `backend/agent.ts`) and keeps all its guardrails. The detailed reason and "Next" text from `data/context/bands.csv` stay in English for now, and the report says so.

To use your own files instead (`components/added-files.tsx`):

1. On the Scan page, press **Use a recording instead**. Choose or drop files: a recording (a data file from `python -m pipeline.ingest`, JSON or one object per line, or an rtl_power / hackrf_sweep CSV), and optionally a Laya questions file or a list of known emitters. The same panel opens a packet sent from the field.
2. Each file is checked as it is added (`lib/laya-files.ts`) and labelled with what it is, or why it cannot be used; it stays until removed.
3. Press **Scan recording**. Chat is paused while Laya has the GPU, and the same pipeline view and report follow. Only the first 100 rows are classified, with the built-in questions unless a questions file was added. Asking the chat to analyze the remaining rows, or a different number, runs Laya on that slice and summarizes it.
4. On the report, **Add data** (next to Package for HQ) adds more recordings, or a list of the devices and emitters known at this site (a name and a frequency each, JSON or CSV; see `pipeline/uploads.py`), so they count as normal. **Scan again with them** rescans the same scene or recording with everything added. The report names the files it includes.

The chat answers from the latest scan only, and says so when the answer is not there.

On the report, tap an **Act now** or **Check soon** row ("Next steps") to open its **review card** in place (`components/review-card.tsx`, from `POST /review`; one row open at a time): what Argus detected, numbered steps, what it looks like as chips, who to call with tap-to-call and email links ("not set up yet" for a phone left blank at sign-in), what to tell them with a **Copy report** button that copies a prefilled report, and what not to do. A grouped row opens the card of its first signal. The card appears at once as the playbook wrote it; the local chat model then may reword the "detected" sentence and the report (never the steps, contacts or urgency), and the card says so if it did. If the model is busy, offline or slower than `ARGUS_POLISH_TIMEOUT_S`, the playbook text stays. An opened packet's rows do not open, because the Laya service does not hold its signals.

Above the chat, the **report** puts the scan in order of risk (`components/site-report.tsx`, from the `risk` summary built by `pipeline/risk.py`). At the top, after the location line: a one-line headline and four levels from the playbook urgency with their counts, **Act now**, **Check soon**, **Log it** and **Normal here** (an empty level is hidden, except Normal here), over a colour bar of the same counts. Then one row per Act now and Check soon finding, identical signals grouped ("Possible drone links at 5.78 and 5.92 GHz"), each with a plain line and the first step of its card, ordered by review: jamming, GPS band, distress beacon, drone link, AIS, safety band, restricted, checks disagree, not sure, unknown. Log it is one grouped row and Normal here one line of kinds, each with **See all**. Under them, a strip of the completed steps (Detected, Named, Checked the site, review cards) with **Replay the scan** and a collapsed **Show the full scan log**. **Browse by type** keeps the tiles: a tile's colour is its worst level and its number how many of its signals share that colour ("3 of 4"), so the levels, the bar and the tiles always agree. **Package for HQ** is at the bottom. It is all computed by the Laya service, not by the chat model, so it appears as soon as a run finishes and always matches the numbers.

**Data view**, under the Knowledge and Data tabs in the Library, opens the Data page in the main area (**Back to scan** returns; the scan and chat keep running behind it). Its top section, **Air View**, reads the latest result, the same summary as the report card: the verdict with a colored edge, the counts as meter bars, every signal with its band, frequency and group (tap one for the reason and what to check next), what the normal signals are, and the **bands to watch here** from `GET /bands` (`bands_to_watch` in `pipeline/lookup.py`: the site's restricted list, then GPS, drone links, and the safety bands normally heard here, each with its line from `bands.csv`). Before any scan it says "Run a scan to see what's in the air here." It shows only what the pipeline returned. Its styles are in `components/data-page.module.css` and touch nothing else.

Below it, **Backend View** (`components/backend-view.tsx`, closed by default, marked **Advanced**) says how far to trust the signal classifier and on which radios, for the team and anyone deciding whether to rely on it. It reads `GET /model-health` and shows: the headline test accuracy with a warning that it overstates field performance; a table per signal type (reliability chip, real test recordings, best score, what it is most often mistaken for, the sample rates it was trained at, and HackRF / RadioHound / B205mini chips; tap a signal for each model's score, its datasets and licences, tap a radio chip for the reason); a radio picker; the data sources with real or simulated and their licence, with an amber line where the licence does not allow sharing; and the known issues from the latest data audit. **Download table (CSV)** and **Download full report (JSON)** save what it shows. Every figure comes from `data/context/model_reliability.json`, `radios.json` (rebuild with `python scripts/build_reliability.py`) and `known_issues.json` (edited by hand when an issue changes status).

Signals from `python -m pipeline.ingest --classify` carry the signal classifier's class, and the result carries how far to trust it (`classifier`, from `data/context/model_reliability.json` and `radios.json`, built by `scripts/build_reliability.py`, served at `GET /model-health`). The report card does not show this; the chat is told it. The demo files carry sample classes chosen by frequency band (`class_source: "placeholder"`, from `context_sources/placeholder_classes.py`); rows from the real classifier have no `class_source`.

**Package for HQ**, on the report card, saves the result as one file, `argus-packet-<site>-<date-time>.json`, so it can be carried offline (USB stick, shared drive) for further analysis. It holds the site and its coordinates, where the data came from (the demo badge for the built-in scene, so demo data is never mistaken for a real recording), the versions of the band table, site profile and model, the verdict, the counts and every signal with its reason and what to check next, worst first. A sha256 fingerprint of the contents is added; its first 8 characters show on screen. At HQ, **Open a packet** on the front page checks the fingerprint and shows the same report card under a banner naming the packet, when it was made and where. A packet whose contents were changed after it was made is refused. The fingerprint catches accidental or casual changes; it is not a signature, so it cannot prove who made the packet. Opening a packet is view-only: it does not replace this computer's result, and the chat keeps answering about that. Making and opening packets happens entirely in the browser (`lib/packet.ts`, tested with `npm test`); nothing is sent anywhere.

**Clear**, or removing a file the result came from, drops the result. It otherwise survives a page reload, until the Laya service restarts.

## Project layout

```
app/                    Next.js App Router pages
app/api/[..._path]/     proxy to the LangGraph server
app/api/pipeline/       proxy to the Laya service
backend/agent.ts        LangGraph graph exported as `graph`
components/library.tsx  file upload, checks and the Run control
components/site-report.tsx  the report: risk levels, rows with next steps, scan strip, browse by type
components/sign-in.tsx      the first screen: "Who's using Argus?" and the role's setup questions
components/review-card.tsx  what to do about one flagged signal: steps, contacts, Copy report
hooks/use-profile.ts    the signed-in role, saved in the browser
lib/review.ts           review card and profile types, tel: links (tests next to it)
components/scan-hero.tsx    the front page: Scan button, pipeline stages, scan log and Heard so far
components/pipeline-view.tsx  the seven pipeline stages with their counts and progress bars
lib/pipeline-trace.ts   the pipeline trace shape (tests next to it)
lib/scan-flow.ts        scan pacing: stage counts, when each log line appears (tests next to it)
lib/risk.ts             risk levels, the headline and log sentences in each language (tests next to it)
components/language-menu.tsx  the language button, and passing the language to the chat
hooks/use-analysis.ts   scan state, added files and the scan source, shared by the pages and the chat
components/added-files.tsx  Use a recording instead, Add data, and the file list they share
components/role-menu.tsx    the role chip at the top right: Switch role, Edit setup
lib/laya-files.ts       what an added file is, and how a scan sends it (tests next to it)
lib/i18n.ts             English, Spanish and French text for the scan page and site report
lib/packet.ts           the field-to-HQ packet: build, fingerprint, open, check (tests next to it)
components/packet.tsx   Package for HQ, Open a packet, and the opened packet view
components/backend-view.tsx  the Data page's Backend View: how far to trust the classifier, and on which radios
lib/backend-view.ts     Backend View types, number formats and the CSV download (tests next to it)
components/data-page.tsx     the Data page (Air View) and its CSS module
hooks/use-view.ts       which page fills the main area: scan or Data
lib/air-view.ts         Air View helpers: frequencies, meter shares, normal signals by kind (tests next to it)
langgraph.json          LangGraph CLI config (graph id, node version, env file)
```

`npm test` runs `lib/*.test.ts`. `npx oxlint` is what CI runs.

at CI runs.

## Deployment security

The bundled proxy rejects browser requests marked same-site or cross-site, so the local app works without exposing `LANGCHAIN_API_KEY` to the client. Request-context checks are not user authentication. Before deploying with a cloud API key, require your application session in `app/api/[..._path]/route.ts` and apply a durable rate limit.
