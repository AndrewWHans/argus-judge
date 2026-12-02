"""The Argus assistant, as it would run on the soldier's chest-mounted phone.

Model choice: Gemma 4 E4B (Google, Apache-2.0). It is built for phones, its
licence satisfies the "open-source tools" rule, and it comes from a US company.
If memory is tight it steps down to Gemma 4 E2B, the faster nested model.

Three rules keep it safe and fast:
  1. The model never decides what to do. "Take cover" and every other action
     come from fixed rules (guidance.py). The model only explains.
  2. The prompt is the fused picture as a short structured summary, not raw data.
  3. Everything works with no model at all: grounded template answers are the
     fallback, and they are what this simulation shows by default.

Speed and memory come from Google's published LiteRT-LM benchmarks (measured on
a Galaxy S26 Ultra). The Galaxy S23 Tactical Edition (Snapdragon 8 Gen 2, 8 GB)
is two chip generations older, so its speed is scaled by ASSUMED_SPEED_VS_REF.
Measure the real figure by running the model on an S23 in Google AI Edge Gallery.

To run the real model instead of the template text, point ARGUS_LLM_URL at any
OpenAI-compatible server running Gemma 4 E4B (llama.cpp server, LM Studio,
Ollama), e.g. http://localhost:8081/v1/chat/completions.
"""
import json
import os
import time
import urllib.request

# Published LiteRT-LM figures (Galaxy S26 Ultra). mem_mb = memory the model needs.
MODELS = {
    "gemma-4-e4b": {"name": "Gemma 4 E4B", "file_mb": 3654,
                    "gpu": {"prefill_tps": 1293, "decode_tps": 22.0, "mem_mb": 3400},
                    "cpu": {"prefill_tps": 195, "decode_tps": 17.7, "mem_mb": 3283}},
    "gemma-4-e2b": {"name": "Gemma 4 E2B", "file_mb": 2583,
                    "gpu": {"prefill_tps": 3808, "decode_tps": 52.1, "mem_mb": 676 + 2583},
                    "cpu": {"prefill_tps": 557, "decode_tps": 47.0, "mem_mb": 1733}},
}
PHONE = {
    "name": "Galaxy S23 Tactical Edition", "chip": "Snapdragon 8 Gen 2", "ram_mb": 8192,
    # ASSUMED: Android + ATAK + its plugins + map tiles keep about half the RAM busy.
    "reserved_mb": float(os.environ.get("ASSUMED_RESERVED_MB", 4096)),
    # ASSUMED: an 8 Gen 2 runs these about half as fast as the S26 Ultra's chip.
    "speed_vs_ref": float(os.environ.get("ASSUMED_SPEED_VS_REF", 0.5)),
}
MAX_ANSWER_WORDS = 70  # short answers keep the wait to a few seconds

SYSTEM_PROMPT = (
    "You are Argus, an assistant on a soldier's ATAK phone. The soldier has no radio "
    "training. Answer in plain English, at most 70 words. Use only the facts in the "
    "PICTURE. Never change or soften the ACTIONS: repeat them as given. If the picture "
    "does not answer the question, say so. Give directions as compass words and "
    "distances as the band and rough metres given.")


def choose_model():
    """Best model that fits beside ATAK in the phone's free memory."""
    free = PHONE["ram_mb"] - PHONE["reserved_mb"]
    for key in ("gemma-4-e4b", "gemma-4-e2b"):
        for backend in ("gpu", "cpu"):
            if MODELS[key][backend]["mem_mb"] <= free:
                return key, backend, free
    return None, None, free


def tokens(text):
    return max(1, len(text) // 4)  # about 4 characters per token for English


def phone_timing(prompt, answer, key, backend):
    m = MODELS[key][backend]
    s = PHONE["speed_vs_ref"]
    ttft = tokens(prompt) / (m["prefill_tps"] * s)
    total = ttft + tokens(answer) / (m["decode_tps"] * s)
    return {"model": MODELS[key]["name"], "backend": backend.upper(), "phone": PHONE["name"],
            "prompt_tokens": tokens(prompt), "answer_tokens": tokens(answer),
            "first_words_s": round(ttft, 1), "full_answer_s": round(total, 1),
            "decode_tokens_per_s": round(m["decode_tps"] * s, 1),
            "note": "Estimated from Google's published S26 Ultra figures x ASSUMED_SPEED_VS_REF."}


def picture_text(pic):
    """The fused picture as the short block the model reads."""
    return json.dumps(pic, indent=1, default=str)


def ask_real_model(prompt):
    url = os.environ.get("ARGUS_LLM_URL")
    if not url:
        return None
    body = json.dumps({"model": os.environ.get("ARGUS_LLM_MODEL", "gemma-4-e4b"),
                       "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                    {"role": "user", "content": prompt}],
                       "max_tokens": 160, "temperature": 0.2}).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["choices"][0]["message"]["content"].strip()


def answer(question, pic):
    """Answer a question about the fused picture. Returns text + phone timing."""
    prompt = f"PICTURE:\n{picture_text(pic)}\n\nQUESTION: {question}"
    key, backend, free = choose_model()
    t0 = time.time()
    try:
        text = ask_real_model(prompt)
        source = "model" if text else "template"
    except Exception as e:  # model server down: fall back, never block the soldier
        text, source = None, f"template (model unreachable: {e.__class__.__name__})"
    if not text:
        text = template_answer(question, pic)
    out = {"answer": text, "text_from": source, "free_memory_mb": free}
    if key:
        out["on_phone"] = phone_timing(SYSTEM_PROMPT + prompt, text, key, backend)
    else:
        out["on_phone"] = {"note": "No model fits in free memory: template answers only."}
    if source == "model":
        out["measured_here_s"] = round(time.time() - t0, 1)
    return out


def _a(word, cap=False):
    art = "an " if word[:1].lower() in "aeiou" else "a "
    return (art.capitalize() if cap else art) + word


def _threat_line(th):
    if th["position"] is None:
        return (f"{_a(th['protocol'], cap=True)} on {th['band']} is being picked up, but nobody's gear can tell "
                f"the direction yet.")
    return (f"{_a(th['protocol'], cap=True)} on {th['band']}, to the {th['direction']} of you, "
            f"{th['distance_text']} ({th['distance_band']}), {th['trend_text']}.")


def template_answer(q, pic):
    """Grounded answers built only from the picture, used when no model is running."""
    q = q.lower()
    threats = pic.get("threats", [])
    if not threats:
        return ("Nothing is being picked up right now. Your squad's sensors are listening, and "
                "Argus will alert you on the map the moment one of them hears a drone.")
    th = threats[0]
    steps = " ".join(f"{i + 1}. {a['text']}" for i, a in enumerate(th["actions"]))
    if any(w in q for w in ("do", "next", "now", "should")):
        return f"{_threat_line(th)} Here's what to do: {steps}"
    if any(w in q for w in ("who", "which", "sensor", "see", "hear", "source", "device", "gear")):
        return (f"{_threat_line(th)} Argus located it from {th['how_located']}. Heard by: "
                + "; ".join(th["sources"]) + ".")
    if any(w in q for w in ("pilot", "operator", "controller", "flying it")):
        if th.get("pilot"):
            return (f"The EW backpack decoded the link, so it also placed the person flying it: "
                    f"{th['pilot']['distance_text']} to the {th['pilot']['direction']} of you. "
                    f"Report it to your team lead; don't move toward it.")
        return ("Nobody's gear has located the person flying it. Only some drone links can be "
                "decoded far enough to show the pilot.")
    if any(w in q for w in ("where", "far", "distance", "close", "pin", "exact", "locat")):
        return (f"{_threat_line(th)} Argus located it from {th['how_located']}, accurate to about "
                f"±{th['uncertainty_m']} m. {th['precision_note']}")
    if any(w in q for w in ("what is", "what's", "kind", "type", "drone")):
        return (f"{_threat_line(th)} Your squad's sensors match its radio link to "
                f"{_a(th['protocol'])}. {steps}")
    return f"{_threat_line(th)} {steps}"
