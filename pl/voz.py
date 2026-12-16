"""Narración con voces neuronales gratuitas (edge-tts) y tiempos de cada palabra.

Los tiempos por palabra permiten que cada cifra o frase aparezca en pantalla
justo cuando la voz la dice.
"""
import asyncio
import json
import os
import subprocess
import wave

VOZ_POR_DEFECTO = "es-MX-JorgeNeural"
VOCES_MUESTRA = ["es-MX-JorgeNeural", "es-AR-TomasNeural", "es-US-AlonsoNeural", "es-ES-AlvaroNeural"]
SR = 48000


def _a_wav(mp3: str, wav: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-ac", "1", "-ar", str(SR), wav], check=True)


def _duracion(wav: str) -> float:
    with wave.open(wav) as w:
        return w.getnframes() / w.getframerate()


async def _tts(texto: str, voz: str, mp3: str, velocidad: str) -> list:
    import edge_tts
    try:
        com = edge_tts.Communicate(texto, voz, rate=velocidad, boundary="WordBoundary")
    except TypeError:
        com = edge_tts.Communicate(texto, voz, rate=velocidad)
    palabras = []
    with open(mp3, "wb") as f:
        async for trozo in com.stream():
            if trozo["type"] == "audio":
                f.write(trozo["data"])
            elif trozo["type"] == "WordBoundary":
                palabras.append([trozo["text"], trozo["offset"] / 1e7])
    return palabras


def narrar(texto: str, destino_base: str, voz: str = VOZ_POR_DEFECTO, velocidad: str = "-6%",
           sin_red: bool = False) -> dict:
    wav = destino_base + ".wav"
    meta = destino_base + ".json"
    if os.path.exists(wav) and os.path.exists(meta):
        return json.load(open(meta))
    palabras = []
    if not sin_red:
        mp3 = destino_base + ".mp3"
        for intento in range(3):
            try:
                palabras = asyncio.run(_tts(texto, voz, mp3, velocidad))
                _a_wav(mp3, wav)
                break
            except Exception as e:  # noqa: BLE001
                print(f"  voz intento {intento + 1} falló: {e}")
        else:
            sin_red = True
    if sin_red:
        # Silencio con la duración aproximada de la lectura, para probar sin internet.
        lista = texto.split()
        dur = max(2.0, len(lista) / 2.5)
        with wave.open(wav, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes(b"\x00\x00" * int(dur * SR))
        palabras = [[p, i * dur / len(lista)] for i, p in enumerate(lista)]
    if not palabras:
        lista = texto.split()
        dur = _duracion(wav)
        palabras = [[p, i * dur / len(lista)] for i, p in enumerate(lista)]
    datos = {"wav": wav, "duracion": _duracion(wav), "palabras": palabras}
    json.dump(datos, open(meta, "w"), ensure_ascii=False)
    return datos


def cuando_dice(palabras: list, clave: str) -> float | None:
    """Segundo (dentro de la escena) en que la voz dice la palabra clave."""
    import unicodedata

    def norm(s):
        s = unicodedata.normalize("NFD", s.lower())
        return "".join(c for c in s if c.isalnum())

    k = norm(clave)
    for texto, t in palabras:
        if k and k in norm(texto):
            return t
    return None
