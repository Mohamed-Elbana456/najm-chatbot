import os
import requests

KEY = os.getenv("GEMINI_API_KEY")
URL = ("https://generativelanguage.googleapis.com/v1beta/models/"
       "gemini-3.1-flash-lite:generateContent?key=" + KEY)

body = {
    "systemInstruction": {"parts": [{"text": "اسمك نجم. اتكلم بالمصري، ردودك قصيرة."}]},
    "contents": [{"role": "user", "parts": [{"text": "اشرحلي الذكاء الاصطناعي كأني عندي ١٠ سنين"}]}],
}

r = requests.post(URL, json=body, timeout=60)
reply = r.json()["candidates"][0]["content"]["parts"][0]["text"]

print(reply)
