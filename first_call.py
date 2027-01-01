import os
import requests

KEY = os.getenv("GEMINI_API_KEY")
URL = ("https://generativelanguage.googleapis.com/v1beta/models/"
       "gemini-3.1-flash-lite:generateContent?key=" + KEY)

# The prompt lives in a text file: prompts/ar or prompts/en.
LANG = os.getenv("LANG_CODE", "ar")
HERE = os.path.dirname(os.path.abspath(__file__))
SYSTEM = open(f"{HERE}/prompts/{LANG}/system.txt").read().strip()
QUESTION = open(f"{HERE}/prompts/{LANG}/question.txt").read().strip()

body = {
    "systemInstruction": {"parts": [{"text": SYSTEM}]},
    "contents": [{"role": "user", "parts": [{"text": QUESTION}]}],
}

r = requests.post(URL, json=body, timeout=60)
reply = r.json()["candidates"][0]["content"]["parts"][0]["text"]

print(reply)
