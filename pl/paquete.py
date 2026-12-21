"""Paquete para subir a mano: portadas, descripciones y versiones para Facebook e Instagram.

Sale todo en salida/subir/:
  youtube/   video.mp4 (el del release), portada_1/2/3.jpg (1280x720, para "Probar y comparar"),
             descripcion.txt, titulos.txt, etiquetas.txt, subtitulos.srt
  facebook/  video_facebook.mp4 (el video completo con subtítulos quemados: en Facebook casi todos
             miran sin sonido), texto.txt
  instagram/ reel.mp4 (vertical 9:16, el gancho + el primer bloque, hasta 90 s, con subtítulos grandes y
             cierre "historia completa en YouTube"), texto.txt
Los Reels de más de 3 minutos no se recomiendan a quien no te sigue, por eso el reel corta antes.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import textwrap

import yaml
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import ia, imagenes

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUENTE = os.path.join(RAIZ, "assets", "fonts", "Montserrat[wght].ttf")
LOGO = os.path.join(RAIZ, "assets", "brand", "PuntoLimite_logo.png")
# misma paleta sobria del video: blanco hueso + un acento ladrillo apagado (y un gris cálido)
ROJO, VERDE, HUESO = (169, 80, 63), (185, 179, 166), (233, 228, 218)


def _fuente(tam: int, peso: str = "Black") -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(FUENTE, tam)
    try:
        f.set_variation_by_name(peso)
    except Exception:  # noqa: BLE001
        pass
    return f


# ---------------------------------------------------------------- portadas
def ideas_portada(ep: dict) -> list[dict]:
    """Tres conceptos distintos de miniatura: texto corto + qué se ve."""
    base = ep.get("miniatura", "")
    try:
        r = ia.pedir("redactor", "Sos diseñador de miniaturas de YouTube para documentales. JSON.",
                     "Proponé 3 miniaturas DISTINTAS para probar en A/B. Cada una: texto (máximo 3 palabras en "
                     "mayúsculas, legible en un celular, sin repetir el título), acento (rojo o verde), y prompt "
                     "(inglés, imagen fotorrealista cinematográfica, dramática y sobria, colores apagados, sujeto en la "
                     "mitad derecha, mitad izquierda oscura y despejada para el texto, sin texto, sin sangre). "
                     "El texto es sobrio y con peso dramático, nada de exclamaciones ni emojis. "
                     f"Formato {{\"miniaturas\": [{{\"texto\": \"\", \"acento\": \"\", \"prompt\": \"\"}}]}}\n"
                     f"Título: {ep.get('titulo', '')}\nConcepto del guion: {base}", como_json=True,
                     tarea="ideas de portada")
        ideas = [m for m in r.get("miniaturas", []) if m.get("texto")][:3]
        if ideas:
            return ideas
    except ia.SinServicio:
        pass
    # sin IA: las 2 últimas palabras de la primera parte del título ("…en la misma isla" → "MISMA ISLA")
    primera = re.split(r"[:,.¿?]", ep.get("titulo", "PUNTO LÍMITE"))[0]
    palabras = re.findall(r"\w+", primera.upper())
    return [{"texto": " ".join(palabras[-2:]), "acento": a, "prompt": base if k == 0 else ""}
            for k, a in enumerate(["rojo", "verde", "rojo"])]


def _fondo(idea: dict, k: int, dir_sal: str, mejores: list[str]) -> Image.Image:
    """La primera portada se genera a propósito; las otras usan las mejores imágenes del video (ahorra cuota)."""
    if k == 0 and idea.get("prompt"):
        try:
            img, _ = imagenes.cloudflare(idea["prompt"] + ", cinematic, dramatic light, high contrast",
                                         imagenes.semilla_fija("portada" + idea["prompt"]))
            if img is not None:
                return imagenes._ajustar(img)
        except imagenes.CupoAgotado:
            pass
    if mejores:
        ruta = mejores[k % len(mejores)]
        img = Image.open(ruta).convert("RGB")
        return _sujeto_a_la_derecha(img, ruta.replace(".jpg", "_prof.png"))
    return Image.new("RGB", (1920, 1080), (20, 22, 26))


def _ocupacion(img: Image.Image, prof: str):
    """Cuánto 'sujeto' hay a cada lado (cercanía según el mapa de profundidad, o detalle si no hay mapa)."""
    import numpy as np
    if os.path.exists(prof):
        d = np.asarray(Image.open(prof).convert("L").resize((480, 270)), dtype=np.float32) / 255
    else:
        g = np.asarray(img.convert("L").resize((480, 270)), dtype=np.float32)
        d = np.abs(np.diff(g, axis=1, prepend=g[:, :1])) / 40
    return float(d[:, :264].mean()), float(d[:, 216:].mean())


def _sujeto_a_la_derecha(img: Image.Image, prof: str) -> Image.Image:
    """El texto va a la izquierda: si lo más cercano (las personas) está a la izquierda, se espeja la imagen."""
    from PIL import ImageOps
    izquierda, derecha = _ocupacion(img, prof)
    return ImageOps.mirror(img) if izquierda > derecha * 1.05 else img


def elegir_fondos(candidatas: list[str], n: int = 3) -> list[str]:
    """Las imágenes con un lado más despejado (para el texto) y un sujeto claro del otro."""
    puntajes = []
    for c in candidatas:
        try:
            img = Image.open(c)
            izq, der = _ocupacion(img, c.replace(".jpg", "_prof.png"))
            puntajes.append((abs(der - izq) / (max(izq, der) + 1e-6), c))
        except Exception:  # noqa: BLE001
            continue
    elegidas, usadas = [], set()
    for _, c in sorted(puntajes, reverse=True):
        escena = re.sub(r"_t\d+\.jpg$|_b\.jpg$|\.jpg$", "", os.path.basename(c))
        if escena not in usadas:
            elegidas.append(c)
            usadas.add(escena)
        if len(elegidas) == n:
            break
    return elegidas


def portada(fondo: Image.Image, texto: str, acento: str, destino: str) -> None:
    W, H = 1280, 720
    img = fondo.convert("RGB").resize((W, H), Image.LANCZOS)
    # contraste y saturación un poco más altos que en el video: la miniatura compite en una grilla
    from PIL import ImageEnhance
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Color(img).enhance(0.92)
    # oscurecer la mitad izquierda para el texto
    sombra = Image.new("L", (W, H))
    d = ImageDraw.Draw(sombra)
    for x in range(W):
        d.line([(x, 0), (x, H)], fill=int(max(0, 200 * (1 - x / (W * 0.62)))))
    img = Image.composite(Image.new("RGB", (W, H), (6, 7, 9)), img, sombra)
    d = ImageDraw.Draw(img)
    color = VERDE if acento == "verde" else ROJO
    # texto en 1 a 3 líneas, lo más grande posible dentro del 58 % izquierdo
    palabras = texto.upper().split()
    lineas = palabras if len(palabras) <= 3 else textwrap.wrap(texto.upper(), 12)
    tam = 190
    while tam > 70:
        f = _fuente(tam)
        anchos = [d.textlength(l, font=f) for l in lineas]
        if max(anchos) < W * 0.47 and tam * 1.02 * len(lineas) < H * 0.66:
            break
        tam -= 6
    y = (H - tam * 1.02 * len(lineas)) / 2
    d.rectangle([62, y - 10, 68, y + tam * 1.02 * len(lineas) - 12], fill=color)
    for i, l in enumerate(lineas):
        relleno = HUESO
        d.text((96, y + i * tam * 1.02), l, font=f, fill=relleno, stroke_width=max(4, tam // 26),
               stroke_fill=(0, 0, 0))
    if os.path.exists(LOGO):
        logo = Image.open(LOGO).convert("RGBA").resize((72, 72))
        img.paste(logo, (W - 100, H - 100), logo)
    img.save(destino, quality=92)


# ---------------------------------------------------------------- textos
def textos(ep: dict, dir_sal: str, destino: str) -> dict:
    pub = open(os.path.join(dir_sal, "publicacion.md"), encoding="utf-8").read()
    m = re.search(r"```\n(.*?)```", pub, re.S)
    descripcion = (m.group(1) if m else ep.get("publicacion", {}).get("gancho", "")).strip()
    p = ep.get("publicacion") or {}
    gancho = p.get("gancho", "")
    tags = p.get("hashtags", [])
    os.makedirs(f"{destino}/youtube", exist_ok=True)
    open(f"{destino}/youtube/descripcion.txt", "w", encoding="utf-8").write(descripcion + "\n")
    open(f"{destino}/youtube/titulos.txt", "w", encoding="utf-8").write(
        f"Título A: {ep.get('titulo', '')}\nTítulo B: {p.get('titulo_b') or ep.get('titulo_b', '')}\n")
    open(f"{destino}/youtube/etiquetas.txt", "w", encoding="utf-8").write(", ".join(map(str, p.get("etiquetas", []))) + "\n")
    os.makedirs(f"{destino}/facebook", exist_ok=True)
    open(f"{destino}/facebook/texto.txt", "w", encoding="utf-8").write(
        f"{ep.get('titulo', '')}\n\n{gancho}\n\nLa historia completa, con fuentes, también en YouTube: "
        f"Punto Límite.\n\n{' '.join(tags)}\n")
    os.makedirs(f"{destino}/instagram", exist_ok=True)
    extra = ["#historiareal", "#documental", "#puntolimite"]
    open(f"{destino}/instagram/texto.txt", "w", encoding="utf-8").write(
        f"{gancho}\n\n👉 La historia completa está en nuestro canal de YouTube (link en la bio).\n\n"
        f"{' '.join(dict.fromkeys(tags + extra))}\n")
    return {"descripcion": descripcion}


# ---------------------------------------------------------------- videos para redes
def _srt_tramo(srt: str, hasta: float, destino: str) -> None:
    bloques, salida = open(srt, encoding="utf-8").read().strip().split("\n\n"), []
    tc = lambda s: sum(float(x) * m for x, m in zip(s.replace(",", ".").split(":"), (3600, 60, 1)))
    for b in bloques:
        lineas = b.split("\n")
        if len(lineas) < 3:
            continue
        a, z = lineas[1].split(" --> ")
        if tc(a) < hasta:
            salida.append("\n".join([str(len(salida) + 1), lineas[1], " ".join(lineas[2:])]))
    open(destino, "w", encoding="utf-8").write("\n\n".join(salida) + "\n")


def _capa_texto(lineas: list, tam: int, color, y: int, destino: str, extra=None) -> None:
    """PNG transparente 1080x1920 con texto centrado en Montserrat Black (ffmpeg no elige bien el peso)."""
    img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = _fuente(tam)
    for i, l in enumerate(lineas):
        w = d.textlength(l, font=f)
        d.text(((1080 - w) / 2, y + i * tam * 1.12), l, font=f, fill=color, stroke_width=6, stroke_fill=(0, 0, 0))
    if extra:
        texto, t2, c2 = extra
        f2 = _fuente(t2)
        w = d.textlength(texto, font=f2)
        d.text(((1080 - w) / 2, y + len(lineas) * tam * 1.12 + 30), texto, font=f2, fill=c2, stroke_width=7,
               stroke_fill=(0, 0, 0))
    img.save(destino)


def reel(dir_sal: str, ep: dict, destino: str, maximo: float = 90) -> float:
    """Vertical 9:16: fondo desenfocado, video al centro, título arriba, subtítulos grandes y cierre."""
    tl = json.load(open(os.path.join(dir_sal, "linea.json"), encoding="utf-8"))
    # corta en el final de una escena, cerca del máximo: gancho + lo que entre del primer bloque
    fines = [e["fin"] for e in tl["escenas"] if e["fin"] <= maximo - 4]
    corte = max(fines) if fines else min(maximo - 4, tl["duracion"])
    srt = os.path.join(dir_sal, "reel.srt")
    _srt_tramo(os.path.join(dir_sal, "subtitulos.srt"), corte, srt)
    titulo = re.split(r":", ep.get("titulo", ""))[0].strip().upper()
    capa_titulo, capa_cierre = os.path.join(dir_sal, "reel_titulo.png"), os.path.join(dir_sal, "reel_cierre.png")
    _capa_texto(textwrap.wrap(titulo, 20)[:3], 70, HUESO, 150, capa_titulo)
    _capa_texto(["HISTORIA COMPLETA", "EN YOUTUBE"], 62, HUESO, 1420, capa_cierre,
                extra=("PUNTO LÍMITE", 84, HUESO))
    # libass mide en una pantalla de 288 de alto: FontSize 12 ≈ 80 px en 1920 (antes 16 ≈ 107 px, enorme);
    # va en la franja de abajo, debajo del video y sin taparlo
    estilo = ("FontName=Montserrat,FontSize=12,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
              "BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV=60,MarginL=24,MarginR=24")
    filtro = (f"[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
              f"boxblur=24:4,eq=brightness=-0.22[fondo];[b]scale=1080:-2[centro];"
              f"[fondo][centro]overlay=0:(H-h)/2,subtitles='{srt}':fontsdir='{os.path.dirname(FUENTE)}':"
              f"force_style='{estilo}'[s];[s][1:v]overlay=0:0[t];"
              f"[t][2:v]overlay=0:0:enable='gte(t,{corte - 0.1:.2f})',tpad=stop_mode=clone:stop_duration=3[v]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-t", f"{corte:.2f}", "-i",
                    os.path.join(dir_sal, "video.mp4"), "-i", capa_titulo, "-i", capa_cierre, "-filter_complex", filtro, "-map", "[v]", "-map", "0:a",
                    "-af", f"apad=pad_dur=3,afade=t=out:st={corte + 1.5:.2f}:d=1.5", "-t", f"{corte + 3:.2f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", destino], check=True)
    return corte + 3


def video_con_subtitulos(dir_sal: str, destino: str) -> None:
    estilo = ("FontName=Montserrat,FontSize=20,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
              "BorderStyle=1,Outline=2.5,Shadow=0,Alignment=2,MarginV=46")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", os.path.join(dir_sal, "video.mp4"), "-vf",
                    f"subtitles='{os.path.join(dir_sal, 'subtitulos.srt')}':fontsdir='{os.path.dirname(FUENTE)}':"
                    f"force_style='{estilo}'", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                    "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", destino], check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("episodio")
    ap.add_argument("--salida", default="salida")
    ap.add_argument("--sin-facebook", action="store_true")
    a = ap.parse_args()
    ep = yaml.safe_load(open(a.episodio, encoding="utf-8"))
    destino = os.path.join(a.salida, "subir")
    os.makedirs(destino, exist_ok=True)
    textos(ep, a.salida, destino)
    shutil.copy(os.path.join(a.salida, "subtitulos.srt"), f"{destino}/youtube/subtitulos.srt")

    # las mejores imágenes del video según el control visual, para las portadas 2 y 3
    candidatas = sorted(glob.glob(os.path.join(a.salida, "[0-9][0-9]_*.jpg")))
    candidatas = [c for c in candidatas if "_prof" not in c and "_fondo" not in c and (open(c + ".origen").read().strip() if os.path.exists(c + ".origen") else "propia") not in ("reemplazo", "cuadro")] \
        if candidatas else []
    mejores = elegir_fondos(candidatas)
    ideas = ideas_portada(ep)
    for k, idea in enumerate(ideas, start=1):
        portada(_fondo(idea, k - 1, a.salida, mejores), idea["texto"], idea.get("acento", "rojo"),
                f"{destino}/youtube/portada_{k}.jpg")
        print(f"  boceto de portada {k}: {idea['texto']}")
    # lo necesario para hacer la versión final con el mejor modelo cuando apruebes un boceto
    for idea in ideas:
        if not idea.get("prompt"):
            idea["prompt"] = ep.get("miniatura", "") or ep.get("titulo", "")
    with open(f"{destino}/youtube/portadas.json", "w", encoding="utf-8") as f:
        json.dump({"titulo": ep.get("titulo", ""), "portadas": ideas}, f, ensure_ascii=False, indent=1)
    dur = reel(a.salida, ep, f"{destino}/instagram/reel.mp4")
    print(f"  reel vertical: {dur:.0f} s")
    if not a.sin_facebook:
        if os.environ.get("PL_FB_VIDEO_LARGO") == "1":  # Facebook va con el Reel; el largo solo si se pide
            video_con_subtitulos(a.salida, f"{destino}/facebook/video_facebook.mp4")
            print("  video de Facebook con subtítulos: listo")


if __name__ == "__main__":
    main()
