"""Montaje documental (REGLAS_DE_MONTAJE.md): cada frase de la narración se resuelve con un tipo de toma.

    ARCHIVO         foto real (la que mandó el dueño o archivo libre); solo la primera toma de su escena
    MAPA_DATO       cuadro dibujado por el sistema: cifra, fecha, ficha, cita, línea de tiempo, expediente o mapa
    OBJETO_ENTORNO  imagen generada de un lugar o un objeto, sin personas en primer plano
    SILUETA         imagen generada con personas de espaldas, a contraluz o lejos (nunca una cara inventada)

Un solo pedido corto y en positivo por imagen, con la estética única del episodio. Cada toma generada trae un
cuadro de respaldo: si no pasa el control en dos intentos, va el cuadro (nunca una imagen rota ni repetida).
"""
from __future__ import annotations

import re

from . import cuadros, etapas, ia

# estética única por defecto: ilustración, que el modelo chico resuelve mejor que fotos de personas
ESTILO = ("dark editorial oil painting, cinematic documentary illustration, muted desaturated palette, visible brush "
          "texture, soft dramatic light, plain unmarked walls, vehicles and papers")
TIPOS = ("ARCHIVO", "MAPA_DATO", "OBJETO_ENTORNO", "SILUETA")
MIN_DATOS = 0.5  # al menos la mitad de cada escena en cuadros (más el archivo real) — meta global 60-70 %


def estilo(ep: dict) -> str:
    return ep.get("estetica") or ESTILO


def _cuadro_valido(c) -> bool:
    if not isinstance(c, dict) or c.get("tipo") not in cuadros.TIPOS:
        return False
    req = {"dato": "valor", "fecha": "fecha", "ficha": "nombre", "cita": "texto", "linea_tiempo": "eventos",
           "expediente": "titulo", "mapa": "lugares"}[c["tipo"]]
    return bool(c.get(req))


def _respaldo(frase: str) -> dict:
    """Cuadro mínimo cuando no hay nada mejor: la frase como cita en pantalla."""
    return {"tipo": "cita", "texto": frase.strip()[:220]}


def planificar_escena(escena: dict, ep: dict, frases: list[str], dir_sal: str, usar_ia: bool,
                      foto_propia: bool) -> list[dict]:
    """Una toma por frase: {tipo, prompt?, cuadro?, seguro, debe_verse, texto?}."""
    plan = None
    if usar_ia:
        lista = "\n".join(f"{k + 1}. {f}" for k, f in enumerate(frases))
        glos = etapas.contexto_visual(escena.get("voz", ""), ep)
        ruta, previo = etapas._cache(dir_sal, "montaje",
                                     f"{escena['id']}|{lista}|{glos}|{foto_propia}|{estilo(ep)}|v1")
        if previo:
            plan = previo.get("tomas")
        else:
            sistema = ("You are the editor of a true-crime / history documentary channel. Your visual language is "
                       "INVESTIGATIVE DOCUMENTARY, not acted scenes: data on screen, maps, documents, real "
                       "places and objects, and people only as silhouettes. Return JSON only.")
            pedido = (
                f"Documentary: {ep.get('titulo', '')}. Place and era: {ep.get('lugar', '')} {etapas._epoca(ep)}\n"
                f"Scene narration (Spanish): {escena.get('voz', '')}\n"
                f"Hint from the script for this scene's image: {escena.get('imagen', {}).get('prompt', '')}\n{glos}\n"
                f"Sentences, one shot each:\n{lista}\n\n"
                "For each sentence choose 'tipo':\n"
                + ("- ARCHIVO: only for sentence 1 (a real photo of this scene already exists).\n" if foto_propia else "")
                + "- MAPA_DATO: a card drawn by the system. 'cuadro' is one of:\n"
                "  {\"tipo\":\"dato\",\"valor\":\"19 millones\",\"etiqueta\":\"de dólares robados\",\"sub\":\"lugar · año\"}\n"
                "  {\"tipo\":\"fecha\",\"fecha\":\"13 de enero de 2006\",\"lugar\":\"Acassuso, Buenos Aires\",\"sub\":\"12:20 hs\"}\n"
                "  {\"tipo\":\"ficha\",\"nombre\":\"Nombre Apellido\",\"apodo\":\"apodo o null\",\"datos\":[\"rol\",\"dato\"]}\n"
                "  {\"tipo\":\"cita\",\"texto\":\"cita textual dicha o escrita en el caso\",\"fuente\":\"quién · dónde\"}\n"
                "  {\"tipo\":\"linea_tiempo\",\"titulo\":\"...\",\"eventos\":[{\"cuando\":\"12:20\",\"que\":\"hecho corto\"}]}\n"
                "  {\"tipo\":\"expediente\",\"titulo\":\"Tribunal / causa\",\"lineas\":[\"...\"],\"sello\":\"palabra o null\"}\n"
                "  {\"tipo\":\"mapa\",\"titulo\":\"...\",\"lugares\":[{\"nombre\":\"etiqueta corta\",\"buscar\":\"dirección, ciudad, país\"}],\"ruta\":true}\n"
                "- OBJETO_ENTORNO: generated illustration of a place, building, street, object or weather, with no "
                "person in the foreground.\n"
                "- SILUETA: generated illustration with people only from behind, backlit or far away (never a "
                "visible face), only when the sentence is about people doing something.\n"
                "Rules: at least half of the shots of the scene are MAPA_DATO (prefer them for names, numbers, dates, "
                "places, sentences of a judge or quotes); at most one SILUETA per scene; never two cards of the "
                "same kind in a row. Card texts are in Spanish and copy names, numbers and dates exactly from the "
                "narration; short (a few words per line); never invent facts. Maps only for real named places.\n"
                "For OBJETO_ENTORNO and SILUETA write 'prompt': ONE positive sentence, max 45 words, in English: "
                "what is seen + where/when + framing. Literal to the sentence (money -> stacks of US dollar bills; "
                "a plan -> drawn plans on a table; snipers -> police snipers on a rooftop aiming at a bank building "
                "across the street). Describe surfaces as plain and unmarked. Do not name brands, institutions or "
                "write any words. Do not list prohibitions. Also give 'seguro': a MAPA_DATO card for that same "
                "sentence (used if the image fails), and 'debe_verse': 1-2 things that must be visible.\n"
                "Optional 'texto': a nickname or sign name (max 3 words) to overlay, only if the sentence names it.\n"
                "Return {\"tomas\": [{\"tipo\": \"...\", \"cuadro\": {...} or null, \"prompt\": \"...\" or null, "
                "\"seguro\": {...} or null, \"debe_verse\": [], \"texto\": null}]} with exactly "
                f"{len(frases)} items.")
            try:
                r = ia.pedir("director", sistema, pedido, como_json=True, tarea=f"montaje {escena['id']}")
                plan = r.get("tomas") if isinstance(r, dict) else None
                if isinstance(plan, list) and len(plan) == len(frases):
                    etapas._guardar(ruta, {"tomas": plan})
                else:
                    plan = None
            except (ia.SinServicio, KeyError, AttributeError, TypeError):
                plan = None
    return _validar(plan, frases, escena, foto_propia)


def _validar(plan, frases, escena, foto_propia) -> list[dict]:
    """El plan se corrige solo: tipos válidos, cuadros completos, respaldo siempre, proporción mínima de datos."""
    out = []
    for k, f in enumerate(frases):
        t = (plan[k] if plan and k < len(plan) and isinstance(plan[k], dict) else {}) or {}
        tipo = t.get("tipo") if t.get("tipo") in TIPOS else None
        seguro = t.get("seguro") if _cuadro_valido(t.get("seguro")) else (
            t.get("cuadro") if _cuadro_valido(t.get("cuadro")) else _respaldo(f))
        if k == 0 and foto_propia:
            tipo = "ARCHIVO"
        elif tipo == "ARCHIVO":
            tipo = None
        if tipo == "MAPA_DATO" and not _cuadro_valido(t.get("cuadro")):
            tipo = "MAPA_DATO" if _cuadro_valido(t.get("seguro")) else None
        if tipo in ("OBJETO_ENTORNO", "SILUETA") and not (t.get("prompt") or "").strip():
            tipo = None
        if tipo is None:  # sin plan: primera toma con la imagen del guion, el resto en cuadros
            if k == 0 and (escena.get("imagen") or {}).get("prompt"):
                tipo, t = "OBJETO_ENTORNO", dict(t, prompt=escena["imagen"]["prompt"])
            else:
                tipo = "MAPA_DATO"
        texto = t.get("texto") if isinstance(t.get("texto"), str) and etapas.cartel_valido(t["texto"], f) else None
        out.append({"tipo": tipo, "frase": f, "prompt": (t.get("prompt") or "").strip(),
                    "cuadro": t.get("cuadro") if _cuadro_valido(t.get("cuadro")) else seguro,
                    "seguro": seguro, "texto": texto,
                    "debe_verse": [x for x in (t.get("debe_verse") or []) if isinstance(x, str)][:2]})
    # una sola silueta por escena
    vistas = 0
    for t in out:
        if t["tipo"] == "SILUETA":
            vistas += 1
            if vistas > 1:
                t["tipo"] = "OBJETO_ENTORNO"
    # proporción mínima de datos: se pasan a cuadro las tomas generadas del final hacia atrás
    def datos():
        return sum(t["tipo"] in ("MAPA_DATO", "ARCHIVO") for t in out)
    for t in reversed(out):
        if datos() >= MIN_DATOS * len(out) or len(out) == 1:
            break
        if t["tipo"] in ("OBJETO_ENTORNO", "SILUETA") and t is not out[0]:
            t["tipo"], t["cuadro"] = "MAPA_DATO", t["seguro"]
    return out


def prompt_final(toma: dict, ep: dict) -> str:
    """Un solo pedido corto y en positivo: qué se ve + estética del episodio (y siluetas sin caras)."""
    base = toma["prompt"].rstrip(". ")
    if toma["tipo"] == "SILUETA":
        base += ", people seen from behind or as dark backlit silhouettes at a distance"
    return f"{base}. {estilo(ep)}"


def chequeo(toma: dict) -> str:
    """Lo que el control visual exige según el tipo de toma."""
    if toma["tipo"] == "SILUETA":
        return ("People must appear only from behind, as silhouettes or far away; a clearly visible frontal face "
                "means ok=false.")
    return "No person in the foreground; a clearly visible face or a close-up of a person means ok=false."
