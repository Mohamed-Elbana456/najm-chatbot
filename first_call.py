import os
import requests

KEY = os.getenv("GEMINI_API_KEY")
URL = ("https://generativelanguage.googleapis.com/v1beta/models/"
       "gemini-3.1-flash-lite:generateContent?key=" + KEY)

# Defaults follow the interface language: ar (default) or en.
LANG = os.getenv("LANG_CODE", "ar")
SYSTEM = ("اسمك نجم. اتكلم بالمصري، ردودك قصيرة." if LANG == "ar"
          else "Your name is Najm. Reply briefly in English.")
QUESTION = ("اشرحلي الذكاء الاصطناعي كأني عندي ١٠ سنين" if LANG == "ar"
            else "Explain AI to me like I am 10 years old")

body = {
    "systemInstruction": {"parts": [{"text": SYSTEM}]},
    "contents": [{"role": "user", "parts": [{"text": QUESTION}]}],
}

r = requests.post(URL, json=body, timeout=60)
reply = r.json()["candidates"][0]["content"]["parts"][0]["text"]

print(reply)
