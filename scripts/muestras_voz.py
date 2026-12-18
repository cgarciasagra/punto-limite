"""Muestras del gancho con varias voces para comparar: Microsoft (actual), Cloudflare aura-2-es y Gemini TTS."""
import base64
import os
import subprocess
import sys
import wave

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pl import voz  # noqa: E402

TEXTO = open(sys.argv[1], encoding="utf-8").read().strip()
SAL = sys.argv[2]
os.makedirs(SAL, exist_ok=True)
cf_id, cf_tok = os.environ.get("CLOUDFLARE_ACCOUNT_ID"), os.environ.get("CLOUDFLARE_API_TOKEN")
gem = os.environ.get("GEMINI_API_KEY")


def a_mp3(origen: str, nombre: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", origen, "-af", "loudnorm=I=-16", "-b:a", "128k",
                    f"{SAL}/{nombre}.mp3"], check=True)
    print("✅", nombre)


# 1) actual
n = voz.narrar(TEXTO, f"{SAL}/tmp_actual")
a_mp3(n["wav"], "1_actual_microsoft")

# 2) Cloudflare aura-2-es, varias voces masculinas
for v in ["nestor", "alvaro", "javier", "aquila", "sirio"]:
    try:
        r = requests.post(f"https://api.cloudflare.com/client/v4/accounts/{cf_id}/ai/run/@cf/deepgram/aura-2-es",
                          headers={"Authorization": f"Bearer {cf_tok}"}, json={"text": TEXTO, "speaker": v},
                          timeout=120)
        if r.ok and r.headers.get("content-type", "").startswith("audio"):
            open(f"{SAL}/tmp_{v}.mp3", "wb").write(r.content)
            a_mp3(f"{SAL}/tmp_{v}.mp3", f"2_cloudflare_{v}")
        else:
            print("❌ aura", v, r.status_code, r.text[:200])
    except Exception as e:  # noqa: BLE001
        print("❌ aura", v, e)

# 3) Gemini TTS con indicación de tono
for v in ["Charon", "Orus", "Algenib"]:
    try:
        cuerpo = {"contents": [{"parts": [{"text": "Narrá en español rioplatense neutro, como narrador de documental "
                                                    "histórico: voz grave, pausada, con tensión contenida, sin "
                                                    "dramatizar de más:\n\n" + TEXTO}]}],
                  "generationConfig": {"responseModalities": ["AUDIO"],
                                       "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": v}}}}}
        r = requests.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent",
                          headers={"x-goog-api-key": gem}, json=cuerpo, timeout=180)
        if not r.ok:
            print("❌ gemini", v, r.status_code, r.text[:200])
            continue
        pcm = base64.b64decode(r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
        with wave.open(f"{SAL}/tmp_g_{v}.wav", "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
        a_mp3(f"{SAL}/tmp_g_{v}.wav", f"3_gemini_{v}")
    except Exception as e:  # noqa: BLE001
        print("❌ gemini", v, e)
