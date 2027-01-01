# app.py — «نجم»: شات بوت كامل بمزود مجاني (Gemini) أو بدون مفتاح (Pollinations)
import json
import os
import re
import urllib.parse
import urllib.request

import requests
from flask import Flask, jsonify, request, render_template, Response

app = Flask(__name__)

GEMINI_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
GEMINI_URL = ("https://generativelanguage.googleapis.com/v1beta/models/"
              + GEMINI_MODEL + ":generateContent?key=")
GEMINI_STREAM_URL = ("https://generativelanguage.googleapis.com/v1beta/models/"
                     + GEMINI_MODEL + ":streamGenerateContent?alt=sse&key=")
FALLBACK_URL = "https://text.pollinations.ai/openai"

DATA = os.path.join(os.path.dirname(__file__), "data")
os.makedirs(DATA, exist_ok=True)
CHATS = os.path.join(DATA, "chats.json")
SETTINGS = os.path.join(DATA, "settings.json")

DEFAULT_SETTINGS = {
    "name": "نجم",
    "style": "مصري بسيط وودود، ردود قصيرة ومفيدة",
    "rules": "لو مش متأكد قول مش متأكد، ومتألفش معلومات.",
}

DEFAULT_SETTINGS_EN = {
    "name": "Najm",
    "style": "Simple, friendly tone, short and useful answers",
    "rules": "If you are not sure, say you are not sure, and never invent information.",
}


def load(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default


def save(path, data):
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def settings(lang="ar"):
    base = DEFAULT_SETTINGS_EN if lang == "en" else DEFAULT_SETTINGS
    s = load(SETTINGS, {})
    # untouched Arabic defaults follow the interface language
    if lang == "en" and all(s.get(k, DEFAULT_SETTINGS[k]) == DEFAULT_SETTINGS[k] for k in DEFAULT_SETTINGS):
        return {**base, **{k: v for k, v in s.items() if v != DEFAULT_SETTINGS.get(k)}}
    return {**base, **s}


def system_prompt(lang="ar"):
    s = settings(lang)
    import datetime
    today = datetime.date.today().isoformat()
    if lang == "en":
        return (f"You are \"{s['name']}\", a smart assistant. Today is {today}. Your style: {s['style']}. {s['rules']} "
                "You have tools: for a recent or uncertain fact, write in your reply "
                "<tool>{\"name\":\"search\",\"query\":\"...\"}</tool> and we will run it. "
                "For math write <tool>{\"name\":\"calc\",\"expr\":\"...\"}</tool>. "
                "If a line starting with \"Tool result\" holds a search result, use it and say you searched Wikipedia. "
                "If it holds a calculation, just give the number and do not mention any search. "
                "Always answer in English, short and clear.")
    return (f"أنت «{s['name']}»، مساعد ذكي. النهاردة {today}. أسلوبك: {s['style']}. {s['rules']} "
            "عندك أدوات: للبحث عن معلومة حديثة أو غير متأكد منها اكتب في ردك "
            "<tool>{\"name\":\"search\",\"query\":\"...\"}</tool> وسيب الباقي علينا. "
            "وللحساب اكتب <tool>{\"name\":\"calc\",\"expr\":\"...\"}</tool>. "
            "لو لقيت سطر نتيجة أداة فيه نتيجة بحث، استخدمها فعلاً وقول إنك بحثت في ويكيبيديا. "
            "ولو فيها نتيجة حساب، قول الرقم بس ومتذكرش أي بحث.")


# ---------------- الأدوات ----------------
def tool_search(query, lang="ar"):
    UA = {"User-Agent": "NajmBot/1.0 (educational demo)"}
    def get(url):
        req = urllib.request.Request(url, headers=UA)
        return urllib.request.urlopen(req, timeout=15).read().decode("utf-8")
    for attempt in range(2):
        try:
            wiki = "en.wikipedia.org" if lang == "en" else "ar.wikipedia.org"
            u = (f"https://{wiki}/w/api.php?action=query&list=search&format=json&srlimit=1&srsearch="
                 + urllib.parse.quote(query))
            d = json.loads(get(u))
            hits = d["query"]["search"]
            if not hits:
                return "No search results for that topic." if lang == "en" else "مفيش نتايج بحث عن الموضوع ده."
            title = hits[0]["title"]
            summary = json.loads(get(f"https://{wiki}/api/rest_v1/page/summary/"
                                     + urllib.parse.quote(title)))
            text = (summary.get("extract") or "")[:900]
            if lang == "en":
                return f'Search result from Wikipedia, "{title}": {text}'
            return f"نتيجة البحث من ويكيبيديا — «{title}»: {text}"
        except Exception:
            continue
    return "Search is not available right now." if lang == "en" else "البحث مش متاح دلوقتي."


def tool_calc(expr, lang="ar"):
    if not re.fullmatch(r"[0-9+\-*/(). %]+", expr or ""):
        return "Expression not allowed." if lang == "en" else "تعبير غير مسموح."
    try:
        value = eval(expr, {"__builtins__": {}}, {})
        return f"Result = {value}" if lang == "en" else f"الناتج = {value}"
    except Exception:
        return "I cannot compute that expression." if lang == "en" else "مش قادر أحسب التعبير ده."


def run_tool(text, lang="ar"):
    m = re.search(r"<tool>(.*?)</tool>", text, re.S)
    if not m:
        return None
    try:
        call = json.loads(m.group(1))
    except Exception:
        return None
    name = call.get("name")
    if name == "search":
        return "search", tool_search(call.get("query", ""), lang)
    if name == "calc":
        return "calc", tool_calc(call.get("expr", ""), lang)
    return None


# ---------------- الموديل ----------------
def build_contents(messages, summary, files, lang="ar"):
    parts = []
    if summary:
        head = "Summary of the earlier conversation: " if lang == "en" else "ملخص المحادثة السابقة: "
        parts.append({"role": "user", "parts": [{"text": head + summary}]})
        parts.append({"role": "model", "parts": [{"text": "Got it, I remember." if lang == "en" else "تمام، فاكر."}]})
    for f in files:
        fhead = f'File "{f["name"]}" content:' if lang == "en" else f"محتوى ملف «{f['name']}»:"
        parts.append({"role": "user", "parts": [{"text": f"{fhead}\n{f['text'][:6000]}"}]})
        parts.append({"role": "model", "parts": [{"text": "Read the file." if lang == "en" else "قريت الملف."}]})
    for m in messages[-12:]:
        parts.append({"role": "model" if m["role"] == "assistant" else "user",
                      "parts": [{"text": m["content"]}]})
    return parts


def call_model(messages, summary="", files=None, lang="ar"):
    files = files or []
    if GEMINI_KEY:
        body = {"contents": build_contents(messages, summary, files, lang),
                "systemInstruction": {"parts": [{"text": system_prompt(lang)}]}}
        r = requests.post(GEMINI_URL + GEMINI_KEY, json=body, timeout=120)
        r.raise_for_status()
        data = json.loads(r.content.decode("utf-8"))
        return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    body = {"model": "openai",
            "messages": [{"role": "system", "content": system_prompt(lang)}] + messages[-12:]}
    r = requests.post(FALLBACK_URL, json=body, timeout=120)
    return r.json()["choices"][0]["message"]["content"]


def stream_model(messages, summary="", files=None, lang="ar"):
    files = files or []
    if GEMINI_KEY:
        body = {"contents": build_contents(messages, summary, files, lang),
                "systemInstruction": {"parts": [{"text": system_prompt(lang)}]}}
        r = requests.post(GEMINI_STREAM_URL + GEMINI_KEY, json=body, stream=True, timeout=180)
        for raw in r.iter_lines(decode_unicode=False):
            if not raw:
                continue
            line = raw.decode("utf-8", "ignore")
            if not line.startswith("data: "):
                continue
            try:
                d = json.loads(line[6:])
                for p in d["candidates"][0]["content"]["parts"]:
                    if p.get("text"):
                        yield p["text"]
            except Exception:
                continue
        return
    body = {"model": "openai", "stream": True,
            "messages": [{"role": "system", "content": system_prompt(lang)}] + messages[-12:]}
    r = requests.post(FALLBACK_URL, json=body, stream=True, timeout=180)
    for raw in r.iter_lines(decode_unicode=False):
        if not raw:
            continue
        line = raw.decode("utf-8", "ignore")
        if not line.startswith("data: "):
            continue
        if line[6:].strip() == "[DONE]":
            break
        try:
            piece = json.loads(line[6:])["choices"][0]["delta"].get("content") or ""
            if piece:
                yield piece
        except Exception:
            continue


def summarize(messages, lang="ar"):
    if len(messages) < 14:
        return ""
    old = messages[:-10]
    txt = "\n".join(f"{m['role']}: {m['content'][:200]}" for m in old)
    try:
        ask = ("Summarize this conversation in 3 lines:\n" if lang == "en"
               else "لخص المحادثة دي في 3 سطور:\n")
        return call_model([{"role": "user", "content": ask + txt}], lang=lang)
    except Exception:
        return ""


# ---------------- المسارات ----------------
@app.route("/")
def home():
    if request.args.get("lang") == "en":
        return render_template("index_en.html")
    return render_template("index.html")


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "POST":
        s = {**settings(), **request.json}
        save(SETTINGS, s)
        return jsonify(s)
    return jsonify(settings(request.args.get("lang", "ar")))


@app.route("/api/chats", methods=["GET", "POST"])
def api_chats():
    chats = load(CHATS, {})
    if request.method == "POST":
        cid = str(int(__import__("time").time() * 1000))
        default_title = "New chat" if request.json.get("lang") == "en" else "محادثة جديدة"
        chats[cid] = {"title": request.json.get("title", default_title),
                      "messages": [], "summary": "", "files": []}
        save(CHATS, chats)
        return jsonify({"id": cid, "chat": chats[cid]})
    return jsonify([{"id": k, "title": v["title"], "count": len(v["messages"])}
                    for k, v in sorted(chats.items(), reverse=True)])


@app.route("/api/chats/<cid>", methods=["GET", "DELETE"])
def api_chat(cid):
    chats = load(CHATS, {})
    if request.method == "DELETE":
        chats.pop(cid, None)
        save(CHATS, chats)
        return jsonify({"deleted": True})
    return jsonify(chats.get(cid, {}))


@app.route("/api/upload", methods=["POST"])
def api_upload():
    f = request.files["file"]
    text = f.read().decode("utf-8", "ignore")
    return jsonify({"name": f.filename, "text": text[:20000]})


@app.route("/api/chat", methods=["POST"])
def chat_stream():
    body = request.json
    cid, text = body.get("chat_id"), body.get("text", "")
    lang = body.get("lang", "ar")
    chats = load(CHATS, {})
    chat = chats.setdefault(cid, {"title": text[:40], "messages": [], "summary": "", "files": []})
    if body.get("files"):
        chat["files"] = body["files"]
    # first real message names the chat, instead of leaving the generic default
    if not chat["messages"] and chat.get("title") in ("", "محادثة جديدة", "New chat", "محادثة"):
        chat["title"] = text[:40]
    chat["messages"].append({"role": "user", "content": text})

    # دورة الأدوات: الموديل بيطلب أداة، إحنا بننفذها ونبعت النتيجة
    tool_used = None
    for _ in range(2):
        try:
            draft = call_model(chat["messages"], chat["summary"], chat["files"], lang)
        except Exception:
            break
        got = run_tool(draft, lang)
        if not got:
            break
        tool_used, tool_out = got
        chat["messages"].append({"role": "user", "content": (f"Tool result: {tool_out}" if lang == "en" else f"نتيجة الأداة: {tool_out}")})

    def generate():
        full = ""
        try:
            for piece in stream_model(chat["messages"], chat["summary"], chat["files"], lang):
                full += piece
                yield piece
        except Exception:
            yield ("Connection problem, try again." if lang == "en" else "حصلت مشكلة في الاتصال، جرب تاني.")
        if full.strip():   # never store an empty reply (an interrupted stream)
            chat["messages"].append({"role": "assistant", "content": full})
        chat["summary"] = summarize(chat["messages"], lang) or chat["summary"]
        chats[cid] = chat
        save(CHATS, chats)

    resp = Response(generate(), mimetype="text/plain; charset=utf-8")
    if tool_used:
        resp.headers["X-Tool"] = tool_used
    if chat["files"]:
        resp.headers["X-Files"] = ",".join(f["name"] for f in chat["files"])
    return resp


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, threaded=True)
