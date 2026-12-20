"""Narración y tiempos de cada palabra.

Voz del canal: Gemini «Charon» (elegida por el dueño), con indicación de tono de narrador de documental.
Como el plan gratis de las voces de Gemini permite pocos pedidos por día, se narra POR BLOQUE (5 o 6 pedidos por
video) y el audio se corta en escenas con los tiempos de cada palabra (Whisper). Si Gemini no responde, TODO el
episodio se narra con la voz de respaldo (Microsoft), para que nunca se mezclen dos voces en un mismo video.

Los tiempos por palabra permiten que cada cifra o frase aparezca en pantalla
justo cuando la voz la dice.
"""
import asyncio
import json
import os
import subprocess
import wave

VOZ_POR_DEFECTO = os.environ.get("PL_VOZ", "gemini:Charon")  # elegida por el dueño; respaldo: Jorge (Microsoft)
VOZ_RESPALDO = "es-MX-JorgeNeural"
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
        previo = json.load(open(meta))
        hecha = previo.get("voz") or VOZ_RESPALDO
        if (hecha == "gemini") == voz.startswith("gemini:") and (hecha == "gemini" or hecha == voz):
            return previo
        for f in (wav, meta):  # hecha con otra voz: se rehace
            os.remove(f)
    palabras = []
    if voz.startswith("gemini:"):
        voz = VOZ_RESPALDO  # Gemini se narra por bloque en narrar_episodio(); acá solo llega si no hubo bloque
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
    datos = {"wav": wav, "duracion": _duracion(wav), "palabras": palabras, "voz": voz}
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


# ---------------------------------------------------------------- Gemini por bloque
ESTILO_GEMINI = os.environ.get("PL_ESTILO_VOZ", (
    "Narrá en español rioplatense neutro, como narrador de documental histórico: voz grave, pausada, con tensión "
    "contenida, sin dramatizar de más. Leé exactamente este texto:"))


def _norm_palabra(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if c.isalnum())


def _gemini_tts(texto: str, nombre: str, wav: str) -> bool:
    import base64
    import requests
    from . import ia
    claves = ia.claves("gemini")
    if not claves:
        return False
    modelos = [m for m in [os.environ.get("PL_GEMINI_TTS"), "gemini-2.5-flash-preview-tts"] if m]
    modelos += [m for m in ia.disponibles("gemini") if "tts" in m and "pro" not in m and m not in modelos]
    cuerpo = {"contents": [{"parts": [{"text": f"{ESTILO_GEMINI}\n\n{texto}"}]}],
              "generationConfig": {"responseModalities": ["AUDIO"],
                                   "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": nombre}}}}}
    for modelo in modelos:
        for clave in claves:
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                                  headers={"x-goog-api-key": clave}, json=cuerpo, timeout=300)
            except Exception as e:  # noqa: BLE001
                print(f"  voz Gemini: {e}")
                continue
            if r.status_code == 429:
                print(f"  voz Gemini {modelo}: cupo del día agotado")
                break  # no se usan otras claves para esquivar el cupo
            if r.status_code in (401, 403):
                continue  # clave caída: la de respaldo
            if r.status_code != 200:
                print(f"  voz Gemini {modelo}: HTTP {r.status_code} {r.text[:150]}")
                break
            try:
                pcm = base64.b64decode(r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
            except (KeyError, IndexError):
                break
            crudo = wav + ".pcm.wav"
            with wave.open(crudo, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", crudo, "-ac", "1", "-ar", str(SR), wav],
                           check=True)
            os.remove(crudo)
            return True
    return False


def _palabras_whisper(wav: str) -> list | None:
    """[(palabra, inicio, fin)] con Whisper (Groq; respaldo Cloudflare)."""
    import requests
    mp3 = wav.replace(".wav", "_w.mp3")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-ac", "1", "-ar", "16000", "-b:a", "48k", mp3],
                   check=True)
    try:
        if os.environ.get("GROQ_API_KEY"):
            r = requests.post("https://api.groq.com/openai/v1/audio/transcriptions",
                              headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
                              files={"file": ("b.mp3", open(mp3, "rb"), "audio/mpeg")},
                              data={"model": "whisper-large-v3-turbo", "language": "es",
                                    "response_format": "verbose_json", "timestamp_granularities[]": "word"},
                              timeout=300)
            if r.ok and r.json().get("words"):
                return [(w["word"], float(w["start"]), float(w["end"])) for w in r.json()["words"]]
        cf_id, cf_tok = os.environ.get("CLOUDFLARE_ACCOUNT_ID"), os.environ.get("CLOUDFLARE_API_TOKEN")
        if cf_id and cf_tok:
            r = requests.post(f"https://api.cloudflare.com/client/v4/accounts/{cf_id}/ai/run/@cf/openai/whisper",
                              headers={"Authorization": f"Bearer {cf_tok}"}, data=open(mp3, "rb").read(), timeout=300)
            if r.ok and r.json().get("result", {}).get("words"):
                return [(w["word"], float(w["start"]), float(w["end"])) for w in r.json()["result"]["words"]]
    except Exception as e:  # noqa: BLE001
        print(f"  tiempos de palabras: {e}")
    finally:
        if os.path.exists(mp3):
            os.remove(mp3)
    return None


MAX_SILENCIO = 2.6   # segundos: más que esto dentro de una escena es una frase que falta
CONTROL_VOZ = 3      # sube cuando cambia el control: lo narrado antes sin control se vuelve a revisar


def _nivel_db(wav: str) -> float:
    """Nivel RMS de un .wav en dB (-120 si está mudo)."""
    import numpy as np
    with wave.open(wav) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    if not len(x):
        return -120.0
    return float(20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-6))


def _cortar_bloque(wav_bloque: str, escenas: list, destinos: list) -> bool:
    """Corta el audio de un bloque en una pista por escena, alineando el texto con las palabras de Whisper."""
    import difflib
    palabras = _palabras_whisper(wav_bloque)
    if not palabras:
        return False
    dur = _duracion(wav_bloque)
    oidas = [_norm_palabra(p[0]) for p in palabras]
    texto, originales = [], []  # (palabra normalizada, número de escena) y la palabra tal como está en el guion
    for k, e in enumerate(escenas):
        for w in e["voz"].split():
            if _norm_palabra(w):
                texto.append((_norm_palabra(w), k))
                originales.append(w)
    sm = difflib.SequenceMatcher(a=[t for t, _ in texto], b=oidas, autojunk=False)
    mapa = {}
    for a0, b0, n in sm.get_matching_blocks():
        for j in range(n):
            mapa[a0 + j] = b0 + j
    # primer índice de Whisper de cada escena (la primera palabra suya que coincide)
    inicios = []
    for k in range(len(escenas)):
        idx = [mapa[i] for i, (_, kk) in enumerate(texto) if kk == k and i in mapa]
        inicios.append(min(idx) if idx else None)
    if inicios[0] is None or sum(x is None for x in inicios) > len(inicios) // 3:
        return False
    for k in range(1, len(inicios)):  # escenas sin coincidencias: se interpolan
        if inicios[k] is None or inicios[k] <= (inicios[k - 1] or 0):
            inicios[k] = min(len(palabras) - 1, (inicios[k - 1] or 0) + 1)
    cortes = [0.0]
    for k in range(1, len(escenas)):
        i = inicios[k]
        fin_ant = palabras[i - 1][2] if i > 0 else palabras[i][1]
        cortes.append((fin_ant + palabras[i][1]) / 2)  # en el silencio entre las dos palabras
    cortes.append(min(dur, palabras[-1][2] + 0.6))  # sin el silencio que a veces queda al final del audio
    malas = []
    for k, (e, base) in enumerate(zip(escenas, destinos)):
        t0, t1 = cortes[k], cortes[k + 1]
        wav = base + ".wav"
        largo = max(0.05, t1 - t0)
        # El recorte va DENTRO del filtro (atrim + asetpts) para que los fundidos cuenten desde el inicio de la
        # escena. Con -ss/-to después de -i, afade veía el reloj del bloque entero y dejaba en silencio total
        # toda escena que no fuera la primera del bloque.
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav_bloque,
                        "-af", f"atrim=start={t0:.3f}:end={t1:.3f},asetpts=PTS-STARTPTS,"
                               f"afade=t=in:d=0.015,afade=t=out:st={max(0.0, largo - 0.03):.3f}:d=0.03",
                        "-ac", "1", "-ar", str(SR), wav], check=True)
        # tiempos de las palabras DEL GUION (así "mil ochocientos" se encuentra aunque Whisper oiga "1864"):
        # las que coinciden toman el tiempo de Whisper y las demás se interpolan entre vecinas
        idx = [i for i, (_, kk) in enumerate(texto) if kk == k]
        tiempos = [palabras[mapa[i]][1] - t0 if i in mapa else None for i in idx]
        conocidos = [(j, t) for j, t in enumerate(tiempos) if t is not None]
        for j in range(len(tiempos)):
            if tiempos[j] is None:
                antes = [c for c in conocidos if c[0] < j]
                despues = [c for c in conocidos if c[0] > j]
                a = antes[-1] if antes else (-1, 0.0)
                b = despues[0] if despues else (len(tiempos), largo)
                tiempos[j] = a[1] + (b[1] - a[1]) * (j - a[0]) / (b[0] - a[0])
        mias = [[originales[i], max(0.0, round(t, 3))] for i, t in zip(idx, tiempos)]
        # control: ¿la voz realmente dice esta escena? (Gemini a veces se saltea frases o deja silencios largos)
        oidas_k = [w for w in palabras if w[1] >= t0 - 0.05 and w[2] <= t1 + 0.05]
        huecos = [b[1] - a[2] for a, b in zip(oidas_k, oidas_k[1:])]
        if oidas_k:
            huecos += [oidas_k[0][1] - t0, t1 - oidas_k[-1][2]]
        cobertura = sum(1 for i in idx if i in mapa) / max(1, len(idx))
        esperado = len(e["voz"].split()) / 2.6
        problema = None
        nivel = _nivel_db(wav)
        if nivel < -50:  # el archivo cortado tiene que sonar: se revisa lo que de verdad entra al video
            problema = f"la pista de la escena quedó muda ({nivel:.0f} dB)"
        elif not oidas_k:
            problema = "no se oye la narración"
        elif max(huecos) > MAX_SILENCIO:
            problema = f"silencio de {max(huecos):.1f} s en medio de la narración"
        elif cobertura < 0.5:
            problema = f"solo se oye el {cobertura:.0%} del texto"
        elif largo > 2.2 * esperado + 2.5:
            problema = f"dura {largo:.0f} s y debería durar unos {esperado:.0f} s"
        if problema:
            malas.append((k, problema))
        datos = {"wav": wav, "duracion": _duracion(wav), "palabras": mias or [[w, 0.0] for w in e["voz"].split()[:1]],
                 "voz": "gemini", "control": CONTROL_VOZ, "problema": problema}
        json.dump(datos, open(base + ".json", "w"), ensure_ascii=False)
    return malas


def narrar_episodio(ep: dict, destinos: list, voz: str = VOZ_POR_DEFECTO, sin_red: bool = False) -> str:
    """Narra todo el episodio antes de producir. Con Gemini: un pedido por bloque y corte por escena.
    Deja cada escena en `destinos[i]` (.wav + .json), donde narrar() la encuentra hecha. Devuelve la voz usada."""
    if sin_red or not voz.startswith("gemini:"):
        return voz
    def hecha_con_gemini(d):
        try:
            j = json.load(open(d + ".json"))
            return j.get("voz") == "gemini" and j.get("control") == CONTROL_VOZ and not j.get("problema") \
                and os.path.exists(d + ".wav")
        except Exception:  # noqa: BLE001
            return False

    if all(hecha_con_gemini(d) for d in destinos):
        return voz
    for d in destinos:  # narraciones viejas con otra voz (de una corrida anterior): se rehacen
        if os.path.exists(d + ".json") and not hecha_con_gemini(d):
            for ext in (".wav", ".json", ".mp3"):
                if os.path.exists(d + ext):
                    os.remove(d + ext)
    nombre = voz.split(":", 1)[1]
    escenas = ep["escenas"]
    bloques, actual = [], []
    for i, e in enumerate(escenas):
        if e.get("capitulo") and actual:
            bloques.append(actual)
            actual = []
        actual.append(i)
    if actual:
        bloques.append(actual)
    # bloques muy largos (> ~380 palabras) se parten en dos para no pasar el máximo de audio por pedido
    partes = []
    for b in bloques:
        palabras = sum(len(escenas[i]["voz"].split()) for i in b)
        if palabras > 380 and len(b) > 1:
            m = len(b) // 2
            partes += [b[:m], b[m:]]
        else:
            partes.append(b)
    carpeta = os.path.dirname(destinos[0])
    for n, b in enumerate(partes):
        if all(hecha_con_gemini(destinos[i]) for i in b):
            continue
        # Gemini a veces corta un bloque largo o deja huecos: se acepta lo que salió bien y se vuelve a pedir
        # desde la primera escena con problemas (hasta 4 pedidos por bloque)
        pendientes, pedidos, ok, ultimo = list(b), 0, True, None
        while pendientes and pedidos < 4:
            wav_b = os.path.join(carpeta, f"bloque_voz_{n:02d}_{pedidos}.wav")
            texto = "\n\n".join(escenas[i]["voz"] for i in pendientes)
            pedidos += 1
            if not _gemini_tts(texto, nombre, wav_b):
                break
            malas = _cortar_bloque(wav_b, [escenas[i] for i in pendientes], [destinos[i] for i in pendientes])
            if malas is False:
                ultimo = "no se pudo alinear el audio con el texto"
                continue
            if not malas:
                pendientes = []
                break
            ultimo = "; ".join(f"{escenas[pendientes[k]]['id']}: {p}" for k, p in malas)
            print(f"  voz Gemini: bloque {n + 1}, pedido {pedidos} con problemas ({ultimo})")
            pendientes = pendientes[malas[0][0]:]
        if pendientes:
            print(f"  voz Gemini: el bloque {n + 1} no quedó completo ({ultimo or 'sin respuesta'})")
            ok = False
        if not ok:
            print("  voz Gemini no disponible: todo el episodio va con la voz de respaldo (no se mezclan voces)")
            for d in destinos:  # se borra lo narrado con Gemini
                for ext in (".wav", ".json", ".mp3"):
                    if os.path.exists(d + ext):
                        os.remove(d + ext)
            return VOZ_RESPALDO
        print(f"  voz Gemini: bloque {n + 1}/{len(partes)} narrado")
    return voz
