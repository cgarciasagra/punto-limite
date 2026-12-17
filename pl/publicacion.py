"""Todo lo que acompaña al video al subirlo: subtítulos, capítulos y ficha para YouTube.

- subtitulos.srt: sale de los tiempos reales de cada palabra de la voz. Subirlo a
  YouTube mejora la retención (mucha gente mira sin sonido) y le da al buscador
  el texto completo del video.
- publicacion.md: título, alternativa para prueba A/B, descripción con capítulos
  y fuentes, etiquetas y la lista de control antes de publicar.
- imagenes.md: de dónde salió cada imagen, para detectar a tiempo un video con
  imágenes de reemplazo.
"""
import os

MAX_LINEA = 42
MAX_DURACION = 4.5


def _tc(seg: float) -> str:
    ms = int(round(seg * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _mmss(seg: float) -> str:
    seg = int(seg)
    h, r = divmod(seg, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _bloques(frase: dict) -> list[tuple[float, float, str]]:
    """Corta la frase en subtítulos de hasta 2 líneas, respetando puntuación y tiempos de palabra."""
    palabras = frase["texto"].split()
    tiempos = [p[1] for p in frase["palabras"]]
    # edge-tts no devuelve la puntuación: alineamos por posición y, si no coincide, repartimos.
    if len(tiempos) != len(palabras):
        tiempos = [frase["dur"] * i / max(1, len(palabras)) for i in range(len(palabras))]
    bloques, actual, ini = [], [], None
    for i, w in enumerate(palabras):
        t = frase["t"] + tiempos[i]
        if ini is None:
            ini = t
        actual.append(w)
        texto = " ".join(actual)
        sig = frase["t"] + (tiempos[i + 1] if i + 1 < len(palabras) else frase["dur"])
        corta = w[-1] in ".?!;:" or (w[-1] == "," and len(texto) > MAX_LINEA * 0.6)
        if corta or len(texto) > MAX_LINEA * 2 - 8 or sig - ini > MAX_DURACION or i == len(palabras) - 1:
            bloques.append((ini, sig, texto))
            actual, ini = [], None
    return bloques


def _dos_lineas(texto: str) -> str:
    if len(texto) <= MAX_LINEA:
        return texto
    pal = texto.split()
    mejor = min(range(1, len(pal)), key=lambda k: abs(len(" ".join(pal[:k])) - len(" ".join(pal[k:]))))
    return " ".join(pal[:mejor]) + "\n" + " ".join(pal[mejor:])


def subtitulos(frases: list, destino: str) -> None:
    n, salida = 1, []
    for fr in frases:
        for a, b, texto in _bloques(fr):
            salida.append(f"{n}\n{_tc(a)} --> {_tc(max(b, a + 0.8))}\n{_dos_lineas(texto)}\n")
            n += 1
    with open(destino, "w", encoding="utf-8") as f:
        f.write("\n".join(salida))


def capitulos(frases: list, duracion: float) -> list[tuple[float, str]]:
    """Capítulos válidos para YouTube: empiezan en 0:00, al menos 3, cada uno de 10 s o más."""
    caps = [(fr["ini"], fr["capitulo"]) for fr in frases if fr.get("capitulo")]
    if not caps:
        return []
    caps[0] = (0.0, caps[0][1])
    limpios = [caps[0]]
    for t, nombre in caps[1:]:
        if t - limpios[-1][0] >= 10:
            limpios.append((t, nombre))
    if duracion - limpios[-1][0] < 10:
        limpios.pop()
    return limpios if len(limpios) >= 3 else []


def ficha_youtube(ep: dict, frases: list, duracion: float, destino: str, creditos: list | None = None) -> None:
    pub = ep.get("publicacion") or {}
    caps = capitulos(frases, duracion)
    fuentes = ep.get("fuentes") or []
    lineas = [f"# {ep.get('titulo', '')}", ""]
    if pub.get("titulo_b"):
        lineas += [f"**Título alternativo (prueba A/B):** {pub['titulo_b']}", ""]
    lineas += ["## Descripción (copiar y pegar)", "", "```"]
    if pub.get("gancho"):
        lineas += [pub["gancho"], ""]
    if caps:
        lineas += ["CAPÍTULOS"] + [f"{_mmss(t)} {n}" for t, n in caps] + [""]
    if fuentes:
        lineas += ["FUENTES"] + [f"• {f}" for f in fuentes] + [""]
    if creditos:
        lineas += ["IMÁGENES DE ARCHIVO (Wikimedia Commons)"] + [f"• {c}" for c in creditos] + [""]
    lineas += ["Las imágenes de este documental son reconstrucciones creadas con inteligencia artificial "
               "a partir de los relatos de época; los grabados, mapas y documentos de archivo son reales.", ""]
    if pub.get("hashtags"):
        lineas += [" ".join(pub["hashtags"][:3])]
    lineas += ["```", ""]
    if pub.get("etiquetas"):
        lineas += ["## Etiquetas", "", ", ".join(map(str, pub["etiquetas"])), ""]
    lineas += [
        "## Antes de publicar",
        "",
        "- [ ] Marcar **Contenido alterado o sintético: Sí** (imágenes realistas que recrean hechos reales).",
        "- [ ] Subir `subtitulos.srt` en Subtítulos → Español.",
        "- [ ] Subir 2 o 3 miniaturas en **Probar y comparar** (prueba A/B de YouTube).",
        "- [ ] Pantalla final apuntando al próximo video (últimos 20 s) y video fijado en comentarios.",
        "- [ ] Revisar que ninguna escena muestre violencia explícita (apto para anunciantes).",
        f"- Duración: {_mmss(duracion)}",
        "",
    ]
    with open(destino, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas))


def informe_imagenes(origenes: dict, errores: dict, dir_sal: str) -> None:
    lineas = ["| Escena | Origen |", "|---|---|"] + [f"| {k} | {v} |" for k, v in origenes.items()]
    if errores:
        lineas += ["", "**Errores de Cloudflare:**", ""] + [f"- `{m}`: {e}" for m, e in errores.items()]
    malas = sum(v == "reemplazo" for v in origenes.values())
    resumen = (f"⚠️ {malas} de {len(origenes)} escenas usaron imagen de reemplazo." if malas
               else f"✅ Las {len(origenes)} escenas tienen imagen real.")
    with open(os.path.join(dir_sal, "imagenes.md"), "w", encoding="utf-8") as f:
        f.write(resumen + "\n\n" + "\n".join(lineas) + "\n")
    print(resumen)
