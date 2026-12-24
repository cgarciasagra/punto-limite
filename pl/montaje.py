"""Montaje documental narrativo (REGLAS_DE_MONTAJE.md): cada frase de la narración tiene su toma, y la imagen
CUENTA la historia. Los datos van como rótulo sobre la imagen, no como pantalla de texto.

    ARCHIVO         foto real del dueño; solo la primera toma de su escena
    ESCENA          reconstrucción cinematográfica de la acción de la frase: personas en plano medio o general,
                    de espaldas, a contraluz o en penumbra (nunca un retrato ni manos en primer plano)
    OBJETO_ENTORNO  el lugar o el objeto del que habla la frase (el túnel, la bóveda, los dólares, la calle)
    MAPA_DATO       pantalla de datos o mapa dibujado por el sistema: poco, solo para ubicar (máx. 1 por escena)

Cada toma generada trae un pedido seguro (el lugar o el objeto, sin personas): si la imagen no pasa el control en dos
intentos, se genera esa. Solo si también falla va un cuadro.
"""
from __future__ import annotations

import re

from . import cuadros, etapas, ia

# estética única por defecto: ilustración, que el modelo chico resuelve mejor que fotos de personas
ESTILO = ("dark editorial oil painting, cinematic documentary illustration, muted desaturated palette, visible brush "
          "texture, soft dramatic light, plain unmarked walls, vehicles and papers")
TIPOS = ("ARCHIVO", "ESCENA", "OBJETO_ENTORNO", "MAPA_DATO", "SILUETA")
GENERADAS = ("ESCENA", "OBJETO_ENTORNO", "SILUETA")
MAX_DATOS_ESCENA = 1  # pantallas de datos por escena (las escenas cortas, ninguna)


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
                                     f"{escena['id']}|{lista}|{glos}|{foto_propia}|{estilo(ep)}|v2")
        if previo:
            plan = previo.get("tomas")
        else:
            sistema = ("You are the film editor of a gripping documentary channel (true crime, heists, "
                       "shipwrecks). Viewers stay because every sentence is SHOWN as a vivid cinematic image that "
                       "tells the story: the action, the place, the decisive object. Text screens bore them. "
                       "Return JSON only.")
            pedido = (
                f"Documentary: {ep.get('titulo', '')}. Place and era: {ep.get('lugar', '')} {etapas._epoca(ep)}\n"
                f"Scene narration (Spanish): {escena.get('voz', '')}\n"
                f"Hint from the script for this scene's image: {escena.get('imagen', {}).get('prompt', '')}\n{glos}\n"
                f"Sentences, one shot each:\n{lista}\n\n"
                "For each sentence choose 'tipo':\n"
                + ("- ARCHIVO: only for sentence 1 (a real photo of this scene already exists).\n" if foto_propia else "")
                + "- ESCENA (the default, most shots): a cinematic reconstruction of exactly what the sentence "
                "narrates, as a film still: the action, the people doing it, the place, the tension. People in "
                "medium or wide shots, from behind, in profile in shadow, backlit or in low light; never a close "
                "portrait, never hands in the foreground.\n"
                "- OBJETO_ENTORNO: when the sentence is about a place or a thing: a dramatic close or wide shot of it "
                "(the tunnel, the vault, the stacks of dollars, the getaway boat, the empty street at night).\n"
                "- MAPA_DATO: rarely, at most one per scene and only if the sentence is ALL about a route on a map "
                "or a list of numbers. 'cuadro' is one of:\n"
                "  {\"tipo\":\"mapa\",\"titulo\":\"...\",\"lugares\":[{\"nombre\":\"etiqueta corta\",\"buscar\":\"dirección, ciudad, país\"}],\"ruta\":true}\n"
                "  {\"tipo\":\"linea_tiempo\",\"titulo\":\"...\",\"eventos\":[{\"cuando\":\"12:20\",\"que\":\"hecho corto\"}]}\n"
                "  {\"tipo\":\"dato\",\"valor\":\"19 millones\",\"etiqueta\":\"de dólares\",\"sub\":\"...\"}\n"
                "Dates, places, names and amounts do NOT need a data screen: put them in 'rotulo', a short Spanish "
                "caption the system overlays on the image (max 6 words, copied exactly from the narration, e.g. "
                "\"Acassuso · 13 de enero de 2006\", \"Luis Mario Vitette\", \"19 millones de dólares\"). Use rotulo "
                "only for the first mention of a date, place, person or key figure; most shots have none.\n"
                "For ESCENA and OBJETO_ENTORNO write 'prompt': ONE positive sentence, max 45 words, in English: who/what "
                "is seen doing what + where/when + framing (wide shot, medium shot from behind, low angle, close-up "
                "of the object). Literal and specific to the sentence (money -> stacks of US dollar bills; a plan -> "
                "drawn plans on a table under a lamp; snipers -> police snipers on a rooftop aiming at the bank "
                "across the street; the robbers enter -> men in grey suits walking into a bank lobby, seen from "
                "behind). Keep the same people, clothes and place across the scene. Describe surfaces as plain and "
                "unmarked; no brands, no institution names, no written words; no list of prohibitions.\n"
                "Also give 'seguro': a safer prompt for the same sentence with NO people (the place or the key object, "
                "same style), and 'debe_verse': 1-2 things that must be visible.\n"
                "Optional 'texto': a nickname or sign name (max 3 words), only if the sentence names one.\n"
                "Return {\"tomas\": [{\"tipo\": \"...\", \"prompt\": \"...\" or null, \"seguro\": \"...\" or null, "
                "\"cuadro\": {...} or null, \"rotulo\": null, \"debe_verse\": [], \"texto\": null}]} with exactly "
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


def rotulo_valido(texto, voz: str) -> bool:
    """Rótulo corto y fiel: cada número y cada nombre propio tiene que estar en la narración de la escena."""
    if not isinstance(texto, str):
        return False
    t = texto.strip()
    if not t or len(t) > 46 or len(t.split()) > 7:
        return False
    v = (voz or "").lower()
    for tok in re.findall(r"[\wÁÉÍÓÚÑáéíóúñ]+", t):
        if (any(ch.isdigit() for ch in tok) or tok[:1].isupper()) and tok.lower() not in v:
            return False
    return True


def _validar(plan, frases, escena, foto_propia) -> list[dict]:
    """El plan se corrige solo: tipos válidos, imagen narrativa por defecto, pocas pantallas de datos, respaldo
    seguro sin personas para cada imagen generada."""
    out = []
    voz = escena.get("voz", "")
    guion = ((escena.get("imagen") or {}).get("prompt") or "").strip()
    for k, f in enumerate(frases):
        t = (plan[k] if plan and k < len(plan) and isinstance(plan[k], dict) else {}) or {}
        tipo = t.get("tipo") if t.get("tipo") in TIPOS else None
        if tipo == "SILUETA":
            tipo = "ESCENA"
        prompt = (t.get("prompt") or "").strip() if isinstance(t.get("prompt"), str) else ""
        seguro = (t.get("seguro") or "").strip() if isinstance(t.get("seguro"), str) else ""
        if k == 0 and foto_propia:
            tipo = "ARCHIVO"
        elif tipo == "ARCHIVO":
            tipo = None
        if tipo == "MAPA_DATO" and not _cuadro_valido(t.get("cuadro")):
            tipo = None
        if tipo in GENERADAS and not prompt:
            tipo = None
        if tipo is None:  # sin plan: la imagen del guion para la escena entera
            tipo, prompt = ("ESCENA", guion) if guion else ("MAPA_DATO", "")
        texto = t.get("texto") if isinstance(t.get("texto"), str) and etapas.cartel_valido(t["texto"], f) else None
        out.append({"tipo": tipo, "frase": f, "prompt": prompt, "seguro": seguro or guion,
                    "cuadro": t.get("cuadro") if _cuadro_valido(t.get("cuadro")) else _respaldo(f),
                    "texto": texto, "rotulo": t.get("rotulo") if rotulo_valido(t.get("rotulo"), voz) else None,
                    "debe_verse": [x for x in (t.get("debe_verse") or []) if isinstance(x, str)][:2]})
    # pocas pantallas de datos: máximo una por escena, ninguna en escenas de una o dos tomas
    tope = MAX_DATOS_ESCENA if len(out) >= 3 else 0
    vistas = 0
    for t in out:
        if t["tipo"] == "MAPA_DATO":
            vistas += 1
            if vistas > tope and (t["prompt"] or t["seguro"]):
                t["tipo"], t["prompt"] = "OBJETO_ENTORNO", t["prompt"] or t["seguro"]
    # nunca dos pantallas de datos seguidas ni un rótulo sobre una pantalla de datos
    for t in out:
        if t["tipo"] == "MAPA_DATO":
            t["rotulo"] = None
    return out


# el modelo de imágenes escribe garabatos en todo papel o pantalla: esos objetos van en blanco o cerrados
_PAPELES = [
    (r"\bnewspaper clippings?\b|\bnewspapers?\b", "folded blank newsprint"),
    (r"\bmug ?shots?\b", "face-down photo prints"),
    (r"\b(?:documents?|papers|files|reports?|dossiers?|letters?|notes?)\b", "blank sheets"),
    (r"\blicen[cs]e plates?\b", "bumper"),
    (r"\b(?:screens?|monitors?)\b", "dark screen"),
    (r"\b(?:open )?(?:books?|notebooks?|diar(?:y|ies)|journals?|ledgers?)\b", "closed leather-bound book"),
    (r"\b(?:leaflets?|pamphlets?|flyers?|posters?)\b", "weathered blank paper sheets"),
    (r"\bevidence markers?\b", "plain evidence cones"),
]


def _sin_papeles(texto: str) -> str:
    for patron, cambio in _PAPELES:
        texto = re.sub(patron, cambio, texto, flags=re.I)
    return texto


def prompt_final(toma: dict, ep: dict, seguro: bool = False) -> str:
    """Un solo pedido corto y en positivo: qué se ve + estética del episodio."""
    base = _sin_papeles((toma["seguro"] if seguro else toma["prompt"]).rstrip(". "))
    if seguro:
        base += ", no people"
    elif toma["tipo"] == "ESCENA":
        base += ", cinematic film still, faces turned away or in shadow"
    if ep.get("_lado_libre") == "izquierda":  # el conductor aparece a la izquierda del video
        base += (". Composition: the main subject placed in the right half of the frame, the left third calm and "
                 "empty (plain dark wall, sky, shadow or soft out-of-focus background)")
    return f"{base}. {estilo(ep)}"


def chequeo(toma: dict, seguro: bool = False, ep: dict | None = None) -> str:
    """Lo que el control visual exige según el tipo de toma. El estilo pintado es a propósito y la época es la de la
    historia: el control no rechaza por eso (en la corrida del 21/12 rechazó 10 imágenes por "es un óleo")."""
    anio = etapas._epoca(ep or {})
    base = ("The painted illustration style is INTENTIONAL: never reject an image for being a painting, for its "
            "texture or palette, or for not being a photograph. Judge only content. "
            + (f"The story happens around {anio}: cars, clothes and phones of that time are correct. " if anio else
               "Cars, clothes and phones of recent decades are correct, not anachronisms. ")
            + "Unreadable marks or blurry blank paper are fine; real readable letters, words or characters in ANY script "
              "(Latin, Japanese, Chinese, Arabic…) are a problem: ok=false. ")
    if (ep or {}).get("_lado_libre") == "izquierda":
        base += ("The narrator will stand over the LEFT third of the frame: if the main subject or any important "
                 "element sits in the left third, ok=false. ")
    if seguro or toma["tipo"] == "OBJETO_ENTORNO":
        return base + "No person in the foreground; a close portrait of a person means ok=false."
    return base + ("People may appear in medium or wide shots, from behind, in profile or in shadow. A close frontal "
                   "portrait with a detailed face, or hands in the foreground, means ok=false.")
