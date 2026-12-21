"""Etapas de calidad repartidas entre los servicios de IA (ver pl/ia.py).

1. verificar   (investigador): descarga las fuentes del episodio y chequea cada dato del guion contra ellas.
2. revisar     (critico):      un segundo modelo, de otra familia, revisa el guion como editor de YouTube.
3. prompt      (redactor):     convierte cada escena en un prompt de imagen preciso de época.
4. ojo         (ojo):          mira cada imagen generada y la rechaza si tiene errores; se regenera.
5. oido        (Groq Whisper): transcribe la voz final y marca palabras mal pronunciadas.
6. empaque     (redactor):     títulos y conceptos de miniatura para prueba A/B.

Todas devuelven Markdown para el informe de aprobación. Si no hay ninguna clave,
cada etapa se saltea sin cortar la producción.
"""
import hashlib
import html
import json
import os
import re
import unicodedata

import requests

from . import ia

LIMITE_FUENTE = 60_000  # caracteres por fuente


# ---------- utilidades
def _cache(dir_sal: str, nombre: str, clave: str):
    ruta = os.path.join(dir_sal, "ia_cache", f"{nombre}_{hashlib.sha1(clave.encode()).hexdigest()[:12]}.json")
    return ruta, (json.load(open(ruta, encoding="utf-8")) if os.path.exists(ruta) else None)


def _guardar(ruta: str, datos) -> None:
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    json.dump(datos, open(ruta, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


NAVEGADOR = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
             "Chrome/130.0 Safari/537.36")


def _texto_de_url(url: str) -> str:
    m = re.match(r"https?://(\w+)\.wikipedia\.org/wiki/(.+)", url)
    if m:  # Wikipedia: texto plano por su API, más limpio y confiable
        r = requests.get(f"https://{m.group(1)}.wikipedia.org/w/api.php", timeout=60,
                         headers={"User-Agent": "PuntoLimite/1.0 (documental educativo)"},
                         params={"action": "query", "prop": "extracts", "explaintext": 1, "format": "json",
                                 "titles": requests.utils.unquote(m.group(2)).replace("_", " ")})
        paginas = r.json()["query"]["pages"].values()
        return re.sub(r"\s+", " ", " ".join(p.get("extract", "") for p in paginas))[:LIMITE_FUENTE]
    r = requests.get(url, timeout=60, headers={"User-Agent": NAVEGADOR, "Accept-Language": "en,es;q=0.8"})
    r.raise_for_status()
    t = r.text
    if "html" in r.headers.get("content-type", ""):
        t = re.sub(r"(?is)<(script|style|nav|footer|header).*?</\1>", " ", t)
        t = re.sub(r"(?s)<[^>]+>", " ", t)
        t = html.unescape(t)
    return re.sub(r"\s+", " ", t).strip()[:LIMITE_FUENTE]


def _guion(ep: dict) -> str:
    return "\n".join(f"[{e['id']}] {e['voz']}" for e in ep["escenas"])


# ---------- 1. verificación de datos
def verificar(ep: dict, dir_sal: str) -> str:
    urls = ep.get("fuentes_url") or []
    textos, fallidas = [], []
    for u in urls:
        try:
            t = _texto_de_url(u)
            if len(t) < 800:
                raise ValueError(f"solo {len(t)} caracteres (página bloqueada o vacía)")
            textos.append(f"=== FUENTE: {u}\n{t}")
        except Exception as e:  # noqa: BLE001
            fallidas.append(f"- {u}: {str(e)[:120]}")
    print(f"  fuentes descargadas: {len(textos)} de {len(urls)}")
    ruta, previo = _cache(dir_sal, "verificar", _guion(ep) + "".join(urls) + str(len(textos)))
    if previo is None:
        sistema = ("Sos un verificador de datos de un documental histórico. Solo podés usar las FUENTES dadas. "
                   "No inventes. Respondé en español y en JSON.")
        pedido = ("Extraé cada afirmación verificable del GUION (fechas, cifras, nombres, lugares, hechos) y "
                  "clasificala contra las FUENTES como: confirmado, dudoso (las fuentes no coinciden o es ambiguo), "
                  "contradicho (las fuentes dicen otra cosa) o sin_fuente. Para cada una: escena, afirmacion, estado, "
                  "evidencia (cita textual breve de la fuente, máx. 25 palabras), fuente (url), correccion "
                  "(solo si no está confirmado). Formato: {\"datos\": [...]}\n\n"
                  f"GUION:\n{_guion(ep)}\n\nFUENTES:\n" + "\n\n".join(textos))
        previo = ia.pedir("investigador", sistema, pedido, como_json=True, tarea="verificar datos")
        _guardar(ruta, previo)
    datos = previo.get("datos", []) if isinstance(previo, dict) else previo
    iconos = {"confirmado": "✅", "dudoso": "🟡", "contradicho": "❌", "sin_fuente": "⚪"}
    malos = [d for d in datos if d.get("estado") in ("contradicho", "dudoso")]
    md = [f"## Verificación de datos ({len(datos)} datos, {len(malos)} para revisar)", ""]
    if not urls:
        md += ["⚠️ El episodio no tiene `fuentes_url`: se verificó solo con el conocimiento del modelo.", ""]
    if fallidas:
        md += ["⚠️ Fuentes que no se pudieron leer:", ""] + fallidas + [""]
    md += ["| | Escena | Dato | Evidencia / corrección |", "|---|---|---|---|"]
    for d in sorted(datos, key=lambda d: ["contradicho", "dudoso", "sin_fuente", "confirmado"].index(
            d.get("estado", "sin_fuente")) if d.get("estado") in iconos else 9):
        nota = d.get("correccion") or d.get("evidencia") or ""
        md.append(f"| {iconos.get(d.get('estado'), '?')} | {d.get('escena', '')} | {d.get('afirmacion', '')} | {nota} |")
    return "\n".join(md)


# ---------- 2. revisión editorial
def revisar(ep: dict, dir_sal: str) -> str:
    ruta, previo = _cache(dir_sal, "revisar", _guion(ep))
    if previo is None:
        sistema = ("Sos editor jefe de un canal de documentales de historia en YouTube en español. Sos exigente y "
                   "concreto. Respondé en español y en JSON.")
        pedido = ("Revisá este guion. Devolvé: retencion (1 a 10), resumen (1 frase), problemas: lista de "
                  "{escena, problema, propuesta} (frases flojas, explicaciones largas, tramos sin pregunta abierta, "
                  "datos que confunden), riesgos: lista de {escena, riesgo} (violencia explícita, afirmaciones sin "
                  "respaldo, algo que no sea apto para anunciantes), mejor_momento (escena) y cierre (cómo llevar al "
                  "próximo video). Formato JSON con esas claves.\n\nTÍTULO: " + ep.get("titulo", "") +
                  "\n\nGUION:\n" + _guion(ep))
        previo = ia.pedir("critico", sistema, pedido, como_json=True, tarea="revisión editorial")
        _guardar(ruta, previo)
    r = previo
    md = [f"## Revisión editorial · retención estimada {r.get('retencion', '?')}/10", "", r.get("resumen", ""), ""]
    if r.get("problemas"):
        md += ["**Para mejorar**", ""] + [f"- `{p.get('escena')}` {p.get('problema')} → {p.get('propuesta')}"
                                           for p in r["problemas"]] + [""]
    if r.get("riesgos"):
        md += ["**Riesgos**", ""] + [f"- `{p.get('escena')}` {p.get('riesgo')}" for p in r["riesgos"]] + [""]
    if r.get("cierre"):
        md += [f"**Cierre sugerido:** {r['cierre']}", ""]
    return "\n".join(md)


# ---------- 3. prompts de imagen

# ---------- coherencia: lo que se ve tiene que coincidir con lo que se dice
_NUMEROS = {"un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
            "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
            "dieciséis": 16, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20,
            "veintiuno": 21, "veintidós": 22, "veintidos": 22, "veintitrés": 23, "veinticuatro": 24,
            "veinticinco": 25, "treinta": 30}
_GENTE = (r"hombres|marineros|náufragos|naufragos|sobrevivientes|tripulantes|personas|oficiales|grumetes|"
          r"mujeres|chicos|niños|soldados|presos|ladrones|socios|agentes|policías|policias|hermanos")


def personas_en(texto: str) -> int | None:
    """Cuántas personas nombra la frase ('iban cinco hombres', 'los 19', 'quedaban tres'), si lo dice."""
    t = texto.lower()
    num = rf"(\d+|{'|'.join(sorted(_NUMEROS, key=len, reverse=True))})"
    patrones = [rf"\b{num}\s+(?:{_GENTE})\b",
                rf"\b{num}\s+(?:llegaron|sobrevivieron|murieron|quedaron|iban|eran|estaban)\b",
                rf"\b(?:los|las|quedaban|quedan|eran|sobrevivieron|iban)\s+{num}\b"]
    hallados = [m for p in patrones for m in re.finditer(p, t)]
    if not hallados:
        return None
    v = min(hallados, key=lambda m: m.start()).group(1)  # la primera cantidad que se nombra
    return int(v) if v.isdigit() else _NUMEROS.get(v)


def _personas(escena: dict) -> int | None:
    n = escena.get("personas")
    return int(n) if isinstance(n, (int, float)) or (isinstance(n, str) and n.isdigit()) else personas_en(escena.get("voz", ""))


def _cuantos(n: int | None) -> str:
    if not n:
        return ""
    distintos = (" Every person must look clearly different from the others: different ages, faces, beards, "
                 "hair, builds and clothes; no repeated or twin faces." if n >= 2 else "")
    if n <= 8:
        return f" Show EXACTLY {n} {'person' if n == 1 else 'people'} in the frame, no more, no fewer." + distintos
    return f" Show a group of about {n} people (not a crowd of hundreds)." + distintos


_FEMENINO = re.compile(r"\b(mujer|mujeres|esposa|madre|hija|niña|niñas|ella|ellas|señora|reina|monja|viuda|novia)\b",
                       re.I)


_CHICOS = re.compile(r"\b(niñ[oa]s?|chic[oa]s?|nene|nenas?|bebés?|hij[oa]s?|criaturas?|adolescentes?|muchach[oa]s?|"
                     r"menores de edad|grumetes?)\b", re.I)


def edad_minima(texto: str) -> int | None:
    """La menor edad que dice el relato ('de veinte años', 'tenía 19 años')."""
    edades = []
    for m in re.finditer(r"(\d+|[a-záéíóúñ]+) años", texto.lower()):
        v = m.group(1)
        n = int(v) if v.isdigit() else _NUMEROS.get(v)
        if n and 0 < n < 120:
            edades.append(n)
    return min(edades) if edades else None


def hay_chicos(ep: dict) -> bool:
    """¿El relato tiene chicos? Solo si los nombra o dice una edad menor de 18."""
    texto = " ".join(e.get("voz", "") for e in ep.get("escenas", []))
    if ep.get("elenco") and re.search(r"ningún chico|ningun chico|sin chicos|no children|ningún niño", str(ep["elenco"]), re.I):
        return False
    n = edad_minima(texto)
    return bool(_CHICOS.search(texto)) or (n is not None and n < 18)


def adultos(descripcion: str) -> str:
    """Para relatos sin chicos: las palabras que hacen dibujar un nene pasan a 'hombre joven adulto'."""
    d = re.sub(r"\b(youths?|boys?|lads?|kids?|teen(?:ager)?s?|young boy)\b", "young adult man", descripcion, flags=re.I)
    d = re.sub(r"\b(girls?)\b", "young adult woman", d, flags=re.I)
    return d + ("" if "adult" in d.lower() else ", adults")


# Reglas fijas de toda imagen (se suman en cada prompt; el control visual las verifica)
REGLAS_IMAGEN = ("Never a close-up of hands and no shot built around hands holding something (the image model deforms "
                 "fingers): show faces at a distance, the place, or objects resting on a surface instead. "
                 "ABSOLUTELY NO WRITING: no letters, words, numbers, signs with text, logos or lettering on cars, "
                 "uniforms, walls or papers (signs and papers are blank; the system adds any text later). Disguises "
                 "and costumes are sober and realistic (a short neat wig of normal volume), never exaggerated or "
                 "carnival-like. Never add hats, caps, surgical caps or head coverings that are not described.")


# ---------- glosario visual: cómo se ve cada cosa que nombra el guion
def glosario_visual(ep: dict, dir_sal: str, usar_ia: bool) -> dict:
    """{término en español: cómo se ve (inglés)} para lo que el modelo de imágenes no conoce o confunde: grupos y
    fuerzas (Grupo Halcón, gendarmería), roles (francotiradores, rehenes), disfraces y ropa reales de las personas,
    vehículos, lugares y objetos del caso, y la grafía exacta de lo que se lee (BANCO RÍO, POLICÍA).
    Se arma una vez por episodio con IA; lo que el guion trae en `glosario_visual` manda sobre lo automático."""
    glos = {}
    if usar_ia:
        texto = "\n".join(e.get("voz", "") for e in ep.get("escenas", []))
        ruta, previo = _cache(dir_sal, "glosario", texto + "v1")
        if previo:
            glos = previo.get("glosario") or {}
        else:
            try:
                r = ia.pedir("investigador", "You are the visual researcher of a documentary. Return JSON only.",
                             f"Documentary: {ep.get('titulo', '')}\nNarration (Spanish):\n{texto[:12000]}\n\n"
                             "List every concrete thing the narration names that an image would have to show and an "
                             "image model could get wrong: police or military units and their real uniforms and gear, "
                             "roles (snipers, hostages, negotiators), the real clothes or disguises of each person, "
                             "vehicles, places, tools and objects of the case, and any words that would be visible on "
                             "signs, cars or uniforms. For each, give the exact Spanish term as written in the "
                             "narration (short, lowercase, as it appears) and a precise, factual visual description "
                             "in English (colors, uniform, equipment, era, country). Use what is documented about this "
                             "real case; do not invent. Return {\"glosario\": {\"término\": \"description\"}}.",
                             como_json=True, tarea="glosario visual")
                glos = r.get("glosario") or {}
                _guardar(ruta, r)
            except (ia.SinServicio, KeyError, AttributeError):
                glos = {}
    glos.update(ep.get("glosario_visual") or {})
    ep["_glosario"] = {k: v for k, v in glos.items() if isinstance(k, str) and isinstance(v, str) and k.strip()}
    return ep["_glosario"]


def contexto_visual(texto: str, ep: dict) -> str:
    """Las entradas del glosario que nombra este texto: así el prompt sabe cómo se ve cada cosa."""
    t = _norm(texto)
    hits = [(k, v) for k, v in (ep.get("_glosario") or {}).items() if _norm(k) and _norm(k) in t]
    if not hits:
        return ""
    return ("The narration names these things; they must look exactly like this: "
            + "; ".join(f"{k} = {v}" for k, v in hits[:6]) + ". ")

_MANOS = re.compile(r"\b(hands?|fingers?|fists?|palms?|gloved|knuckles?)\b", re.I)
_ROPA = re.compile(r"\b(jacket|shirt|t-shirt|tee|suit|uniform|coat|hoodie|sweatshirt|sweater|overalls|dungarees|"
                   r"vest|blazer|jeans|trousers|cap|hat|helmet|wig|clothes|clothing|outfit|dressed|wearing)\b", re.I)
_INGLES = re.compile(r"\b(POLICE|SHERIFF|BANK)\b|sign (reading|that reads|saying)|text (reading|saying)|labeled|lettering")


def problemas_prompt(escena: dict, ep: dict) -> list[str]:
    """Lo que un prompt de escena hace mal según las reglas fijas (sin IA: siempre corre)."""
    p = (escena.get("imagen") or {}).get("prompt") or ""
    out = []
    if _MANOS.search(p):
        out.append("muestra manos")
    if _INGLES.search(p) and not re.search(r"POLIC[IÍ]A|en espa[nñ]ol|in Spanish", p):
        out.append("pide texto que puede salir en inglés")
    pers = ep.get("personajes") or {}
    desc = " ".join(pers[x].get("descripcion", "") for x in (escena.get("personajes") or []) if x in pers).lower()
    if desc:
        ajenas = {m.lower() for m in _ROPA.findall(p)} - set(re.findall(r"[a-z-]+", desc)) - {
            "wearing", "dressed", "clothes", "clothing", "outfit"}
        if ajenas:
            out.append("le cambia la ropa a un personaje (" + ", ".join(sorted(ajenas)) + ")")
    if re.search(r"\bwig\b", p, re.I) and not re.search(r"short|neat|normal volume|discreet", p, re.I):
        out.append("peluca sin describir (sale exagerada)")
    return out


def sanear_prompts(ep: dict, dir_sal: str, usar_ia: bool) -> list[str]:
    """Antes de generar: revisa cada prompt contra las reglas y reescribe los que las rompen. Corre en toda
    producción (también en guiones viejos), así los errores no dependen de que alguien los corrija a mano."""
    cambios = []
    pers = ep.get("personajes") or {}
    for pid, d in pers.items():  # cada protagonista necesita UNA ropa fija descripta
        if not _ROPA.search(d.get("descripcion", "")):
            d["descripcion"] = d.get("descripcion", "") + ", always the same plain dark everyday clothes"
            cambios.append(f"{pid}: no tenía ropa fija; se le fijó una")
    for e in ep.get("escenas", []):
        im = e.get("imagen") or {}
        malos = problemas_prompt(e, ep)
        if not malos or not im.get("prompt"):
            continue
        nuevo = None
        if usar_ia:
            ruta, previo = _cache(dir_sal, "saneado", im["prompt"] + vestuario(e, ep) + "v1")
            if previo:
                nuevo = previo.get("prompt")
            else:
                try:
                    r = ia.pedir("redactor", "You fix prompts for a photorealistic image model. English only. "
                                 "Return JSON {\"prompt\": \"...\"}.",
                                 f"Prompt: {im['prompt']}\nProblems: {'; '.join(malos)}\nRules: {REGLAS_IMAGEN} "
                                 + vestuario(e, ep) + "Rewrite the prompt keeping the same scene and meaning, fixing "
                                 "every problem. Do not describe clothes for those people other than the ones given.",
                                 como_json=True, tarea=f"sanear {e['id']}")
                    _guardar(ruta, r)
                    nuevo = r.get("prompt")
                except (ia.SinServicio, KeyError):
                    nuevo = None
        if not nuevo or problemas_prompt(dict(e, imagen=dict(im, prompt=nuevo)), ep):
            # sin IA (o si la IA no lo arregló): se quitan las partes problemáticas a mano
            nuevo = _MANOS.sub("objects", im["prompt"])
            nuevo = re.sub(r"\bwig\b", "short neat dark men's wig of normal volume", nuevo, flags=re.I)
            if e.get("personajes"):
                nuevo += ". " + vestuario(e, ep)
        e["imagen"] = dict(im, prompt=nuevo)
        cambios.append(f"{e['id']}: {'; '.join(malos)} → corregido")
    return cambios


def vestuario(escena: dict, ep: dict) -> str:
    """Los personajes de la escena con su aspecto y su ropa fija: la toma no les cambia la vestimenta."""
    pers = ep.get("personajes") or {}
    quienes = [p for p in (escena.get("personajes") or []) if p in pers]
    if not quienes:
        return ""
    return ("People in this shot, exactly as described, wearing exactly these clothes (never change their outfit, "
            "no uniforms or costumes unless written here): "
            + "; ".join(pers[p].get("descripcion", "") for p in quienes) + ". ")


def elenco(ep: dict) -> str:
    """Quiénes pueden aparecer en las imágenes. Si la historia es solo de hombres, lo exige en cada imagen."""
    # Solo reglas demográficas. Nunca se copia el texto de `elenco`: si describe personas (los ladrones, sus
    # disfraces), el modelo las mete en TODAS las imágenes (pasó: la banda posando en juzgados y joyerías).
    if ep.get("elenco"):
        e = str(ep["elenco"])
        if re.search(r"solo hombres|sólo hombres|only (adult )?men", e, re.I):
            return " Cast: only adult men; no women and no children anywhere in the image."
        return " All people are adults; no children or teenagers." if not hay_chicos(ep) else ""
    texto = " ".join(e.get("voz", "") for e in ep.get("escenas", []))
    if not _FEMENINO.search(texto):
        return " Cast: only adult men; no women and no children anywhere in the image."
    if not hay_chicos(ep):
        return " Cast: all people are adults; no children or teenagers anywhere in the image."
    return ""


def _epoca(ep: dict) -> str:
    estilo = ep.get("estilo_imagen", "")
    m = re.search(r"\b(1[5-9]\d\d|20[0-2]\d)\b", estilo + " " + ep.get("titulo", ""))
    return m.group(1) if m else ""


def coherencia_pauta(ep: dict, dir_sal: str) -> list[str]:
    """Revisa la pauta visual completa antes de aprobarla: cantidades, época, ropa y objetos.
    Corrige los prompts que contradicen la narración y deja en cada escena una nota de chequeo.
    Devuelve observaciones para el dueño."""
    obs = []
    epoca = _epoca(ep)
    solo_hombres = "only adult men" in elenco(ep)
    for e in ep.get("escenas", []):
        n = personas_en(e.get("voz", ""))
        if n and e.get("personas") is None:
            e["personas"] = n
        if solo_hombres:
            e["solo_hombres"] = True
    lista = "\n".join(f"[{e['id']}] VOZ: {e['voz']} | IMAGEN: {(e.get('imagen') or {}).get('prompt') or 'foto de archivo'}"
                      f"{' | PERSONAS: ' + str(e['personas']) if e.get('personas') else ''}" for e in ep.get("escenas", []))
    ruta, previo = _cache(dir_sal, "coherencia", lista + epoca)
    if previo is None:
        sistema = ("Sos el jefe de continuidad de un documental histórico. Revisás que cada imagen coincida con la "
                   "narración y con la época. Respondé en JSON.")
        pedido = (f"Época y lugar: {epoca} · {ep.get('estilo_imagen', '')}\nTítulo: {ep.get('titulo', '')}\n\n"
                  "Para CADA escena revisá: (1) cantidades: si la voz dice 5 hombres, la imagen no puede mostrar una "
                  "multitud ni 7 personas; (2) época: ropa, peinados, herramientas, barcos, edificios y luz de ese año; "
                  "(3) objetos y lugar coherentes con lo narrado; (4) nada que contradiga una cifra o un dato del guion; "
                  "(5) si la escena COMPARA dos grupos (por ejemplo 19 contra 5), la imagen tiene que mostrar el "
                  "contraste: devolvé también \"prompt2\" para una imagen partida (la primera con un grupo y su "
                  "cantidad, prompt2 con el otro grupo y su cantidad), con personas de caras claramente distintas; "
                  "(6) si la historia es solo de hombres, ninguna mujer ni chico. "
                  "Devolvé {\"escenas\": [{\"id\", \"ok\": true/false, \"problema\": \"...\", \"prompt\": "
                  "\"prompt corregido en inglés (solo si ok es false)\", \"chequeo\": \"nota corta en español de qué "
                  "verificar en la imagen final, ej.: 5 hombres, ropa de marinero de 1864, sin objetos modernos\"}]}\n\n"
                  + lista)
        try:
            previo = ia.pedir("critico", sistema, pedido, como_json=True, tarea="coherencia de la pauta")
            _guardar(ruta, previo)
        except ia.SinServicio:
            previo = {}
    por_id = {e["id"]: e for e in ep.get("escenas", [])}
    corregidas = 0
    for r in (previo.get("escenas") or []) if isinstance(previo, dict) else []:
        e = por_id.get(r.get("id"))
        if not e:
            continue
        if r.get("chequeo"):
            e["chequeo"] = r["chequeo"]
        if r.get("ok") is False and r.get("prompt") and (e.get("imagen") or {}).get("prompt"):
            e["imagen"]["prompt"] = r["prompt"]
            corregidas += 1
            obs.append(f"Coherencia `{e['id']}`: {r.get('problema', 'corregido')}")
        if r.get("prompt2") and not e.get("imagen2") and (e.get("imagen") or {}).get("prompt"):
            if r.get("prompt"):
                e["imagen"]["prompt"] = r["prompt"]
            e["imagen2"] = {"prompt": r["prompt2"]}
            obs.append(f"Contraste `{e['id']}`: imagen partida para mostrar los dos grupos")
    for e in ep.get("escenas", []):  # nota mínima aunque no haya IA
        if not e.get("chequeo"):
            partes = []
            if e.get("personas"):
                partes.append(f"{e['personas']} persona{'s' if e['personas'] != 1 else ''}")
            if epoca:
                partes.append(f"ropa y objetos de {epoca}")
            partes.append("sin objetos modernos")
            e["chequeo"] = ", ".join(partes)
    if corregidas:
        obs.insert(0, f"Coherencia visual: corregí {corregidas} imágenes que contradecían la narración o la época.")
    return obs


def mejorar_prompt(escena: dict, ep: dict, dir_sal: str) -> str:
    base = escena["imagen"]["prompt"]
    if escena.get("pedida"):  # toma escrita a mano: se respeta tal cual, solo se suman época, cantidad y elenco
        return (base + (f", accurate for the year {_epoca(ep)}" if _epoca(ep) else "") + "."
                + _cuantos(_personas(escena)) + elenco(ep))
    ruta, previo = _cache(dir_sal, "prompt", base + escena["voz"] + ep.get("estilo_imagen", "") + vestuario(escena, ep)
                          + contexto_visual(escena["voz"], ep) + "v4")
    if previo:
        return previo["prompt"]
    # los agregados viven en el tercio inferior y en la esquina superior derecha: ahí no puede haber caras
    if escena.get("agregados"):
        espacio = ("main subject in the upper two thirds of the frame, keep the lower third and the top-right "
                   "corner calm and dark (ground, sea, shadow), no faces there")
    else:
        espacio = "classic cinematic composition"
    sistema = ("You write prompts for a photorealistic image model for a historical documentary. English only. "
               "One paragraph, max 90 words. Return JSON {\"prompt\": \"...\"}.")
    pedido = (f"Documentary: {ep.get('titulo', '')}\nNarration of this shot (Spanish): {escena['voz']}\n"
              f"Draft prompt: {base}\n\nRewrite it: concrete period-accurate details (clothing, tools, ships, light), "
              f"camera framing and lens, weather. Composition: {espacio}, because text will appear there. "
              "Faces must never be in the lower third. Moody, sober, desaturated color grade. "
              + vestuario(escena, ep) + contexto_visual(escena["voz"], ep) + REGLAS_IMAGEN
              + " The image must show what the narration names (groups, people, objects, actions). "
              "No logos, no modern objects, no gore, no blood, "
              "no dead bodies, no weapons pointed at people."
              + (f" Everything (clothing, hair, tools, ships, buildings) must be accurate for the year {_epoca(ep)}."
                 if _epoca(ep) else "") + _cuantos(_personas(escena)) + elenco(ep))
    try:
        r = ia.pedir("redactor", sistema, pedido, como_json=True, tarea=f"prompt {escena['id']}")
        _guardar(ruta, r)
        return r["prompt"]
    except (ia.SinServicio, KeyError):
        return base + _cuantos(_personas(escena)) + elenco(ep)


# Regla de ritmo: cada pocos segundos cambia el tipo de plano, en este ciclo:
# general/histórico -> detalle -> contraste (otro ángulo, escala o luz que marque el dato de la frase)
PLANOS = ["wide establishing shot that shows the whole place and situation",
          "close-up detail shot of an object, a document, a texture or a face that carries the sentence "
          "(never hands: the image model deforms fingers)",
          "contrasting shot: a different angle, scale or light (high angle, low angle or silhouette) that "
          "underlines the key fact of the sentence"]


def cartel_valido(texto: str, frase: str) -> bool:
    """Un cartel sobreimpreso solo si es corto (un nombre, un apodo, un letrero) y la frase nombra algo escrito."""
    t = (texto or "").strip()
    return bool(t) and len(t.split()) <= 3 and len(t) <= 24 and bool(re.search(
        r"cartel|letrero|apod|grafiti|pintad|inscrip|bautiz|conocid[oa] como|llamad[oa]", frase or "", re.I))


def dirigir_escena(escena: dict, ep: dict, frases: list[str], dir_sal: str, usar_ia: bool) -> list[dict] | None:
    """El director planifica TODAS las tomas de una escena de una vez, con el mejor modelo: para cada frase decide
    qué se ve (lo que la frase nombra, en concreto), quién aparece (de la lista del elenco, o nadie), cuántas
    personas, qué tiene que verse sí o sí y si hay un texto que el sistema debe escribir encima (carteles, apodos).
    Planificar la escena entera da continuidad: el mismo lugar, la misma gente, la misma ropa."""
    if not usar_ia or not frases:
        return None
    pers = ep.get("personajes") or {}
    elenco_txt = "\n".join(f"- {pid}: {d.get('descripcion', '')}" for pid, d in pers.items()) or "(none)"
    glos = contexto_visual(escena.get("voz", ""), ep)
    lista = "\n".join(f"{k + 1}. {f}" for k, f in enumerate(frases))
    ruta, previo = _cache(dir_sal, "director", f"{escena['id']}|{escena.get('voz')}|{lista}|{elenco_txt}|{glos}|v1")
    if previo:
        return previo.get("tomas")
    sistema = ("You are the film director of a photorealistic historical documentary. You decide, sentence by "
               "sentence, the exact image the viewer sees while hearing it. Return JSON only.")
    pedido = (
        f"Documentary: {ep.get('titulo', '')}. Era and place: {_epoca(ep) or ''} {ep.get('lugar', '')}\n"
        f"Main image of this scene (already made): {escena['imagen'].get('prompt', '')}\n"
        f"Whole narration of the scene (Spanish): {escena.get('voz', '')}\n"
        f"Recurring cast (id: how they look, always the same clothes):\n{elenco_txt}\n{glos}\n"
        f"Sentences, one shot each:\n{lista}\n\n"
        "For EACH sentence write one shot. Rules:\n"
        "1. Literal and concrete: the image shows what the sentence names. Abstract ideas become their concrete "
        "object: money/resources/funding -> stacks of US dollar bills; a plan -> hand-drawn plans and maps on a "
        "table; time passing -> a calendar or a clock; a trial -> a courtroom; a phone negotiation -> a man on a "
        "telephone. Never a vague mood shot.\n"
        "2. Actions have a target and a context in the same frame: snipers are shown aiming their scoped rifles "
        "at the bank building, which is visible; a police unit storming is shown at the bank entrance.\n"
        "3. Who appears: list in 'personajes' ONLY the cast ids that are physically in this shot. Police, "
        "gendarmes, hostages, judges and crowds are NOT cast members: when the sentence is about them, "
        "'personajes' is [] and no robber appears. A role word that refers to a cast member (the mechanic, the "
        "technician, the man in the grey suit) means that cast id, with exactly his description.\n"
        "4. Continuity: same place, light and clothes as the rest of the scene unless the sentence moves.\n"
        "5. No writing in the image at all. If the sentence names something written (a sign, a note, a "
        "nickname, a banner, a headline), the object appears blank and 'texto' holds the exact words to "
        "overlay, in Spanish, spelled exactly as in the narration; otherwise 'texto' is null.\n"
        "6. Never a close-up of hands. No gore, no weapons pointed at people.\n"
        "Return {\"tomas\": [{\"prompt\": \"English, max 80 words, photorealistic\", \"personajes\": [ids], "
        "\"personas\": number of people visible or null, \"debe_verse\": [\"1 to 3 things a viewer must "
        "clearly see\"], \"texto\": null or \"EXACT TEXT\"}]} with exactly " + str(len(frases)) + " items.")
    try:
        r = ia.pedir("director", sistema, pedido, como_json=True, tarea=f"director {escena['id']}")
        tomas = r.get("tomas") if isinstance(r, dict) else None
        if not isinstance(tomas, list) or len(tomas) != len(frases):
            return None
        limpias = []
        for t in tomas:
            if not isinstance(t, dict) or not t.get("prompt"):
                return None
            limpias.append({"prompt": str(t["prompt"]),
                            "personajes": [p for p in (t.get("personajes") or []) if p in pers],
                            "personas": t.get("personas") if isinstance(t.get("personas"), int) else None,
                            "debe_verse": [x for x in (t.get("debe_verse") or []) if isinstance(x, str)][:3],
                            "texto": t["texto"].strip() if isinstance(t.get("texto"), str)
                            and cartel_valido(t["texto"], frases[len(limpias)]) else None})
        _guardar(ruta, {"tomas": limpias})
        return limpias
    except (ia.SinServicio, KeyError, AttributeError, TypeError):
        return None


def prompt_toma(escena: dict, ep: dict, frase: str, k: int, dir_sal: str, usar_ia: bool) -> str:
    """Prompt de imagen para la toma k de una escena: lo que se ve mientras la voz dice `frase`.

    Con IA, el redactor escribe una toma nueva y concreta para esa frase, del mismo lugar y momento.
    Sin IA, se varía el plano de la imagen principal (como un montaje con varios ángulos).
    """
    base = escena["imagen"].get("prompt", "")
    plano = PLANOS[k % len(PLANOS)]
    if not usar_ia:
        return f"{plano} of the same scene: {base}"
    ruta, previo = _cache(dir_sal, "toma", f"{base}|{frase}|{k}|{contexto_visual(frase, ep)}|v4")
    if previo:
        return {"prompt": previo["prompt"], "debe_verse": previo.get("debe_verse") or []}
    sistema = ("You write prompts for a photorealistic image model for a historical documentary. English only. "
               "One paragraph, max 80 words. Return JSON {\"prompt\": \"...\", \"debe_verse\": [\"...\"]}.")
    pedido = (f"Documentary: {ep.get('titulo', '')}\nMain shot of this scene: {base}\n"
              f"What the narrator says during THIS shot (Spanish): {frase}\n\n"
              f"Write shot number {k + 1} of the scene. FIRST RULE: the image shows what this sentence names "
              "(if it says snipers, we see snipers; if it names a police unit, we see that unit as described; if "
              "it names a person, an object or an action, that is the subject). Only if the sentence names nothing "
              f"concrete, use a {plano} of the same place, time and people. Concrete period-accurate details"
              + (f" for the year {_epoca(ep)}" if _epoca(ep) else "") + "."
              + _cuantos(personas_en(frase) or (_personas(escena) if "wide" in plano else None)) + elenco(ep) + " "
              + vestuario(escena, ep) + contexto_visual(frase, ep) + REGLAS_IMAGEN + " "
              "No logos, no modern objects, no gore, no blood, no dead bodies, no weapons pointed at people. "
              "If the sentence is about a death or a crime, show the place, an object, documents or the "
              "investigation instead of the act. In debe_verse list, in English, the 1 to 3 things a viewer must "
              "clearly see for the image to match the sentence (for example: 'police snipers with scoped rifles').")
    try:
        r = ia.pedir("redactor", sistema, pedido, como_json=True, tarea=f"toma {escena['id']}_{k}")
        _guardar(ruta, r)
        return {"prompt": r["prompt"], "debe_verse": [x for x in (r.get("debe_verse") or []) if isinstance(x, str)]}
    except (ia.SinServicio, KeyError):
        return f"{plano} of the same scene: {base}"


# ---------- 4. control visual
def ojo(imagen_jpg: str, escena: dict) -> dict:
    """{'ok': bool, 'puntaje': 1-10, 'problemas': [...]}. Si no hay servicio, aprueba."""
    with open(imagen_jpg, "rb") as f:
        datos = f.read()
    epoca = escena.get("epoca")
    tipo_imagen = "illustration (painted on purpose)" if escena.get("ilustracion") else "photo"
    sistema = (f"You are a strict {tipo_imagen} editor for a historical documentary"
               + (f" set in {epoca}: clothing, hats, hair, tools, ships and buildings must fit that year (no costumes "
                  f"from other centuries, nothing modern)" if epoca else "") + ". Return JSON only.")
    n = _personas(escena)
    pedido = (f"Shot description: {escena['imagen'].get('prompt', '')}\n"
              + ("This shot was written by the editor: judge it against the shot description first.\n"
                 if escena.get("pedida") else "")
              + f"What the narrator says while this image is on screen (Spanish): {escena.get('voz', '')}\n"
              + (f"The narration implies {n} {'person' if n == 1 else 'people'}: count the people in the image; "
                 f"if the count is clearly different (for example a crowd, or {n + 2} instead of {n}), ok=false.\n"
                 if n else "")
              + (f"Check list from the editor: {escena['chequeo']}\n" if escena.get("chequeo") else "")
              + (f"Recurring characters must look and dress exactly like this: {escena['vestuario']} If a character "
                 "wears other clothes (another jacket, a uniform, a suit, a costume) or another person has that "
                 "character's face and clothes, ok=false.\n" if escena.get("vestuario") else "")
              + ("If the cast should be only adult men and the image shows a woman, ok=false.\n"
                 if escena.get("solo_hombres") else "")
              + ("All people in this story are adults: if the image shows a child or a teenager, ok=false.\n"
                 if escena.get("sin_chicos") else "")
              + (f"Count every person carefully: anything other than exactly {n} is ok=false.\n" if n and n <= 8 else "")
              + ("If two or more people have almost the same face (twins or clones), ok=false.\n"
                 if (n or 0) >= 2 or not n else "") +
              (f"The image MUST clearly show: {'; '.join(escena['debe_verse'])}. If any of these is missing or "
               "shown wrong (for example civilians instead of a police unit), ok=false.\n"
               if escena.get("debe_verse") else "")
              + (escena.get("contexto") or "")
              + "Read the image: ANY readable letters or words (signs, cars, uniforms, walls, papers, logos) are "
              "ok=false, because the image model misspells them (the system writes text itself). "
              "If the picture is a collage, a split or stacked frame, or two images joined together, ok=false. " +
              "Hands: if any visible hand has missing, extra or fused fingers or looks deformed, ok=false; a close-up "
              "centered on hands is also ok=false. Writing in English (for example POLICE on a car or uniform) is "
              "ok=false: this story happens in a Spanish-speaking country. "
              "Check this image for: deformed hands or faces, extra limbs, visible text or watermarks, "
              + ("" if escena.get("ilustracion") else "modern objects or clothing, wrong era, ") + "gore, blood, wounds, dead bodies, weapons pointed at people, and above all whether it shows what the narrator is saying (for example, "
              "if he talks about exhausted starving castaways, clean well-dressed men are wrong). "
              "Return {\"ok\": true/false, \"puntaje\": 1-10, \"problemas\": [\"...\"]}. "
              "ok=false for problems a viewer would notice or when the image does not match the narration.")
    try:
        nota = ia.pedir("ojo", sistema, pedido, imagenes=[datos], como_json=True, tarea=f"control {escena['id']}")
    except ia.SinServicio:
        return {"ok": True, "puntaje": None, "problemas": ["sin control (no hay servicio de visión)"]}
    # A veces el modelo devuelve una lista ([{...}]) o algo que no es un dict: se normaliza para no cortar la producción.
    if isinstance(nota, list):
        nota = next((x for x in nota if isinstance(x, dict)), None)
    if not isinstance(nota, dict):
        return {"ok": True, "puntaje": None, "problemas": ["control ilegible (respuesta sin formato)"]}
    return nota


# ---------- 5. control de pronunciación
def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if c.isalnum() or c == " ")


def _whisper(clave: str) -> str:
    try:
        ids = [m["id"] for m in requests.get("https://api.groq.com/openai/v1/models", timeout=30,
                                             headers={"Authorization": f"Bearer {clave}"}).json().get("data", [])]
        w = sorted([i for i in ids if "whisper" in i], key=lambda i: ("turbo" not in i, i))
        return w[0] if w else "whisper-large-v3-turbo"
    except Exception:  # noqa: BLE001
        return "whisper-large-v3-turbo"


def oido(audio: str, ep: dict) -> str:
    clave = os.environ.get("GROQ_API_KEY")
    if not clave:
        return ""
    try:
        with open(audio, "rb") as f:
            r = requests.post("https://api.groq.com/openai/v1/audio/transcriptions",
                              headers={"Authorization": f"Bearer {clave}"},
                              files={"file": ("voz.mp3", f, "audio/mpeg")},
                              data={"model": os.environ.get("PL_WHISPER_MODELO") or _whisper(clave),
                                    "language": "es", "response_format": "json"}, timeout=300)
        r.raise_for_status()
        oido_txt = set(_norm(r.json()["text"]).split())
    except Exception as e:  # noqa: BLE001
        return f"## Control de pronunciación\n\nNo se pudo transcribir: {e}\n"
    ia.USO.append({"tarea": "control de pronunciación", "servicio": "groq", "modelo": "whisper", "segundos": 0})
    guion = set(_norm(" ".join(e["voz"] for e in ep["escenas"])).split())
    # Whisper escribe los números en cifras ("1864"): las palabras numéricas no cuentan como error
    numeros = set(_norm("uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis "
                        "diecisiete dieciocho diecinueve veinte veinti treinta cuarenta cincuenta sesenta setenta "
                        "ochenta noventa cien ciento doscientos trescientos cuatrocientos quinientos seiscientos "
                        "setecientos ochocientos novecientos mil millon millones").split())
    raras = sorted(w for w in guion - oido_txt if len(w) > 4 and w not in numeros
                   and not any(w.startswith(n) for n in ("veinti", "dieci")))
    if not raras:
        return "## Control de pronunciación\n\n✅ Whisper entendió todas las palabras del guion.\n"
    return ("## Control de pronunciación\n\nPalabras que Whisper no reconoció (posible mala pronunciación; si es un "
            "nombre propio, escribirlo como se pronuncia en el campo `voz`):\n\n" + ", ".join(f"`{w}`" for w in raras)
            + "\n")


# ---------- 6. empaque
def empaque(ep: dict, dir_sal: str) -> str:
    ruta, previo = _cache(dir_sal, "empaque", _guion(ep) + ep.get("titulo", ""))
    if previo is None:
        sistema = ("Sos estratega de empaque de YouTube para documentales de historia en español rioplatense neutro. "
                   "Nada de clickbait falso: todo lo que promete el título tiene que estar en el video. JSON.")
        pedido = ("Proponé 5 títulos (máx. 60 caracteres, con una cifra o contraste fuerte) y 3 conceptos de "
                  "miniatura (máx. 3 palabras de texto, qué se ve, colores). Formato {\"titulos\": [...], "
                  "\"miniaturas\": [{\"texto\": \"\", \"imagen\": \"\"}]}.\n\nTÍTULO ACTUAL: " +
                  ep.get("titulo", "") + "\n\nGUION:\n" + _guion(ep))
        previo = ia.pedir("redactor", sistema, pedido, como_json=True, tarea="títulos y miniaturas")
        _guardar(ruta, previo)
    md = ["## Títulos y miniaturas para probar", ""] + [f"- {t}" for t in previo.get("titulos", [])] + [""]
    md += [f"- **{m.get('texto')}**: {m.get('imagen')}" for m in previo.get("miniaturas", [])]
    return "\n".join(md) + "\n"
