"""Reemplaza la voz de un video ya filmado por Gemini Charon, sin volver a filmar.

Cada escena con Charon se ajusta (sin cambiar el tono) a la duración exacta que tenía la voz anterior, así
imágenes, textos en pantalla y subtítulos quedan sincronizados. Después se rearma la mezcla (ambiente, música,
golpes) con la voz nueva y se monta sobre el video existente.

  python scripts/revoz.py episodio.yaml salida video.mp4 entrega
"""
import json
import os
import shutil
import subprocess
import sys
import wave

import numpy as np
import yaml

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["PL_CAPAS"] = "0"
from pl import audio, producir, voz  # noqa: E402

ep_ruta, sal, video, entrega = sys.argv[1:5]
os.makedirs(entrega, exist_ok=True)
ep = yaml.safe_load(open(ep_ruta, encoding="utf-8"))
orig = [os.path.join(sal, f"{i:02d}_{e['id']}_voz") for i, e in enumerate(ep["escenas"])]
nuevo_dir = os.path.join(sal, "charon")
os.makedirs(nuevo_dir, exist_ok=True)
nuevas = [os.path.join(nuevo_dir, os.path.basename(o)) for o in orig]

usada = voz.narrar_episodio(ep, nuevas, "gemini:Charon")
if not usada.startswith("gemini"):
    sys.exit("No se pudo narrar con Charon (cupo de Gemini o error): no se cambia nada.")

ratios = []
for o, n in zip(orig, nuevas):
    d_old = json.load(open(o + ".json"))["duracion"]
    jn = json.load(open(n + ".json"))
    d_new = jn["duracion"]
    r = d_new / d_old
    ratios.append(r)
    tmp = n + "_ajustada.wav"
    filtros = []
    x = r
    while x > 2.0:  # atempo acepta hasta 2.0 por etapa
        filtros.append("atempo=2.0"); x /= 2.0
    while x < 0.5:
        filtros.append("atempo=0.5"); x /= 0.5
    filtros.append(f"atempo={x:.5f}")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", n + ".wav", "-af", ",".join(filtros),
                    "-ac", "1", "-ar", str(voz.SR), tmp], check=True)
    # largo exacto de la voz anterior (relleno o recorte de milisegundos)
    with wave.open(tmp) as w:
        datos = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    objetivo = int(round(d_old * voz.SR))
    datos = np.pad(datos, (0, max(0, objetivo - len(datos))))[:objetivo]
    with wave.open(o + ".wav", "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(voz.SR); w.writeframes(datos.tobytes())
    jn["palabras"] = [[p, round(t / r, 3)] for p, t in jn["palabras"]]
    jn["duracion"] = d_old
    jn["wav"] = o + ".wav"
    json.dump(jn, open(o + ".json", "w"), ensure_ascii=False)
print(f"Charon ajustado a los tiempos del video: velocidad media x{np.mean(ratios):.2f} "
      f"(mín x{min(ratios):.2f}, máx x{max(ratios):.2f})")

# línea de tiempo desde la caché (sin red: no se genera ninguna imagen nueva)
tl = producir.armar_linea_de_tiempo(ep, sal, True, "es-MX-JorgeNeural", usar_ia=False)
au = tl["_audio"]
mezcla = os.path.join(sal, "mezcla_charon.wav")
audio.mezclar(tl["duracion"], au["voces"], au["ambientes"], au["golpes"], au["roces"], au["tics"], mezcla,
              au["musicas"], au.get("bloques"))
sola = os.path.join(sal, "voz_charon_sola.wav")
audio.mezclar(tl["duracion"], au["voces"], [], [], [], [], sola, [], [])
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", sola, "-af", "loudnorm=I=-16:TP=-1.5",
                "-c:a", "aac", "-b:a", "160k", os.path.join(entrega, "voz_charon_sola.m4a")], check=True)
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", mezcla, "-map", "0:v", "-map", "1:a",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-maxrate", "10M", "-bufsize", "20M",
                "-pix_fmt", "yuv420p", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k",
                "-shortest", os.path.join(entrega, "video_charon.mp4")], check=True)
print("listo")
