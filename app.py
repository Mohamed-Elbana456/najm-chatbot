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


def load(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default


def save(path, data):
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def settings():
    s = load(SETTINGS, {})
    return {**DEFAULT_SETTINGS, **s}


def system_prompt(lang="ar"):
    s = settings()
    import datetime
    today = datetime.date.today().isoformat()
    if lang == "en":
        return (f"You are \"{s['name']}\", a smart assistant. Today is {today}. Your style: {s['style']}. {s['rules']} "
                "You have tools: for a recent or uncertain fact, write in your reply "
                "<tool>{\"name\":\"search\",\"query\":\"...\"}</tool> and we will run it. "
                "For math write <tool>{\"name\":\"calc\",\"expr\":\"...\"}</tool>. "
                "When the conversation contains a line starting with \"Tool result\", actually use it in your answer "
                "and say you searched Wikipedia. Always answer in English, short and clear.")
    return (f"أنت «{s['name']}»، مساعد ذكي. النهاردة {today}. أسلوبك: {s['style']}. {s['rules']} "
            "عندك أدوات: للبحث عن معلومة حديثة أو غير متأكد منها اكتب في ردك "
            "<tool>{\"name\":\"search\",\"query\":\"...\"}</tool> وسيب الباقي علينا. "
            "وللحساب اكتب <tool>{\"name\":\"calc\",\"expr\":\"...\"}</tool>. "
            "لما تلاقي في المحادثة سطر بيبدأ بـ«نتيجة البحث»، استخدمه فعلاً في ردك وقول إنك بحثت في ويكيبيديا.")


# ---------------- الأدوات ----------------
def tool_search(query):
    UA = {"User-Agent": "NajmBot/1.0 (educational demo)"}
    def get(url):
        req = urllib.request.Request(url, headers=UA)
        return urllib.request.urlopen(req, timeout=15).read().decode("utf-8")
    for attempt in range(2):
        try:
            u = ("https://ar.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=1&srsearch="
                 + urllib.parse.quote(query))
            d = json.loads(get(u))
            hits = d["query"]["search"]
            if not hits:
                return "مفيش نتايج بحث عن الموضوع ده."
            title = hits[0]["title"]
            summary = json.loads(get("https://ar.wikipedia.org/api/rest_v1/page/summary/"
                                     + urllib.parse.quote(title)))
            text = (summary.get("extract") or "")[:900]
            return f"نتيجة البحث من ويكيبيديا — «{title}»: {text}"
        except Exception:
            continue
    return "البحث مش متاح دلوقتي."


def tool_calc(expr):
    if not re.fullmatch(r"[0-9+\-*/(). %]+", expr or ""):
        return "تعبير غير مسموح."
    try:
        return f"الناتج = {eval(expr, {'__builtins__': {}}, {})}"
    except Exception:
        return "مش قادر أحسب التعبير ده."


def run_tool(text):
    m = re.search(r"<tool>(.*?)</tool>", text, re.S)
    if not m:
        return None
    try:
        call = json.loads(m.group(1))
    except Exception:
        return None
    name = call.get("name")
    if name == "search":
        return "search", tool_search(call.get("query", ""))
    if name == "calc":
        return "calc", tool_calc(call.get("expr", ""))
    return None


# ---------------- الموديل ----------------
def build_contents(messages, summary, files):
    parts = []
    if summary:
        parts.append({"role": "user", "parts": [{"text": "ملخص المحادثة السابقة: " + summary}]})
        parts.append({"role": "model", "parts": [{"text": "تمام، فاكر."}]})
    for f in files:
        parts.append({"role": "user", "parts": [{"text": f"محتوى ملف «{f['name']}»:\n{f['text'][:6000]}"}]})
        parts.append({"role": "model", "parts": [{"text": "قريت الملف."}]})
    for m in messages[-12:]:
        parts.append({"role": "model" if m["role"] == "assistant" else "user",
                      "parts": [{"text": m["content"]}]})
    return parts


def call_model(messages, summary="", files=None, lang="ar"):
    files = files or []
    if GEMINI_KEY:
        body = {"contents": build_contents(messages, summary, files),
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
        body = {"contents": build_contents(messages, summary, files),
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


def summarize(messages):
    if len(messages) < 14:
        return ""
    old = messages[:-10]
    txt = "\n".join(f"{m['role']}: {m['content'][:200]}" for m in old)
    try:
        return call_model([{"role": "user", "content": "لخص المحادثة دي في 3 سطور:\n" + txt}])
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
    return jsonify(settings())


@app.route("/api/chats", methods=["GET", "POST"])
def api_chats():
    chats = load(CHATS, {})
    if request.method == "POST":
        cid = str(int(__import__("time").time() * 1000))
        chats[cid] = {"title": request.json.get("title", "محادثة جديدة"),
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
    chat["messages"].append({"role": "user", "content": text})

    # دورة الأدوات: الموديل بيطلب أداة، إحنا بننفذها ونبعت النتيجة
    tool_used = None
    for _ in range(2):
        try:
            draft = call_model(chat["messages"], chat["summary"], chat["files"], lang)
        except Exception:
            break
        got = run_tool(draft)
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
            yield "حصلت مشكلة في الاتصال، جرب تاني."
        chat["messages"].append({"role": "assistant", "content": full})
        chat["summary"] = summarize(chat["messages"]) or chat["summary"]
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
