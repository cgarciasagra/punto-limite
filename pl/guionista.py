"""Etapas 2, 3 y 4: guion largo con tensión, pauta de imágenes + agregados y entrega para aprobación.

Entradas posibles:
  --oportunidad propuestas.json --elegida 2     una de las 3 propuestas de la Etapa 1
  --tema "texto"                                un tema o caso que propone el dueño del canal
  --guion archivo.txt                           un guion escrito por el dueño: se respeta casi literal
  --revisar episodios/x/episodio.yaml --cambios "texto"   pedido de cambios sobre un guion ya armado

Reglas fijas del canal (las del brief):
  - Rubros: historia narrativa y crimen (robos, estafas emblemáticas, mafia, narcotráfico, historias de vida).
  - Español claro, directo y con ritmo; nada de tono académico ni relleno. 1.300 a 1.700 palabras (8-12 min).
  - Estructura fija en 5 bloques: gancho (30-45 s) → contexto → primer giro → segundo giro/resolución →
    desenlace y cierre seco. Cada bloque se escribe por separado con su meta de palabras (~300-350) y con
    todo lo ya narrado a la vista, para que el guion no se caiga a la mitad.
  - El largo sale de hechos, decisiones, contradicciones, cronología y consecuencias: se detecta y se corrige
    el relleno (frases de manual e ideas repetidas).
  - Cada bloque: imagen principal con movimiento suave y el agregado exacto en pantalla.
  - Solo hechos que estén en las fuentes. Lo dudoso se dice con cautela o se deja afuera.
Salida: episodios/<slug>/episodio.yaml + aprobacion.md (título, miniatura, guion y pauta para revisar).
"""
import argparse
import json
import os
import re
import unicodedata

import requests
import yaml

from . import etapas, ia

REGLAS = """REGLAS DEL CANAL (obligatorias):
- Rubros: historia narrativa (casos reales, supervivencia, giros históricos) y crimen (robos y estafas
  emblemáticos o extraordinarios, capos de la mafia, narcotraficantes y sus historias de vida, asesinatos
  famosos, desapariciones y muertes sin resolver célebres: casos que conmocionaron a un país o al mundo, con
  juicios, libros, prensa de la época o documentales que los respalden).
- CRÍMENES, DESAPARICIONES Y CASOS SIN RESOLVER: se cuenta la HISTORIA (quiénes eran, qué pasó antes, la
  investigación, las pistas, las contradicciones, qué quedó sin respuesta), nunca el detalle del daño. Cero sangre,
  heridas, cuerpos o descripciones sanguinarias: la muerte se nombra con sobriedad y se pasa a la investigación.
  La víctima es una persona con nombre e historia, no un objeto de morbo. En casos sin resolver nadie es culpable
  sin condena: "sospechoso", "nunca fue acusado", "fue absuelto", tal como digan las fuentes. Nada de teorías
  presentadas como hechos. Nada de casos con víctimas menores de edad.
- Español rioplatense neutro, claro, directo y con ritmo. Nada de tono académico.
- FRASES PARA DECIR DE MEMORIA: el dueño lo narra con un sistema que le dicta frase por frase, así que cada
  oración tiene como máximo 14 palabras, y entre dos signos de puntuación (coma, punto, punto y coma, dos puntos,
  signos de pregunta o exclamación) nunca hay más de 9 palabras. Una idea por oración. Preferí el punto a la coma.
  Nada de subordinadas encadenadas ni paréntesis. Sujeto, verbo y dato: "Eran treinta y un hombres. Nadie los
  buscaba." en vez de una oración larga con tres comas.
- Entre 1.300 y 1.700 palabras de narración en total (8 a 12 minutos).
- ESTRUCTURA FIJA EN 5 BLOQUES:
  1. GANCHO (30-45 s, 90-110 palabras): conflicto, contradicción o pérdida concreta, con una cifra brutal y una
     pregunta que el espectador no se pueda sacar de la cabeza.
  2. CONTEXTO / PLIEGUE INICIAL (300-350 palabras): quiénes, dónde, cuándo y qué estaba en juego.
  3. PRIMER GIRO O COMPLICACIÓN (300-350 palabras).
  4. SEGUNDO GIRO, RESOLUCIÓN O INVESTIGACIÓN (300-350 palabras).
  5. DESENLACE Y CIERRE SECO (180-230 palabras): qué fue de cada protagonista, las cifras finales y el dato que
     cierra la historia. Termina en una frase seca sobre los HECHOS. PROHIBIDO el tono de charla motivacional o de
     autoayuda: nada de moralejas, ni comparaciones con empresas, trabajo, equipos, familias, proyectos o "tu
     vida", ni preguntas al espectador ("si alguna vez…", "¿y vos?"), ni pedir likes o suscripciones. Es un canal
     de historia, no de negocios: el espectador saca sus propias conclusiones.
- PROHIBIDO EL RELLENO: el largo sale de hechos, decisiones, contradicciones, cronología y consecuencias. Nunca
  repetir la misma idea con otras palabras. Nada de frases de manual ("cabe destacar", "es importante mencionar",
  "a lo largo de la historia", "sin lugar a dudas", "en conclusión", "como veremos").
- Una pregunta abierta o un adelanto cada 60-90 segundos ("pero lo que encontraron en el norte era peor").
- SOLO hechos que estén en las FUENTES. Lo dudoso se dice con cautela o se deja afuera. Nunca inventes cifras,
  fechas, nombres ni citas.
- Apto para anunciantes: nada de violencia explícita ni morbo (lo terrible se insinúa), nada que glorifique el
  delito (se muestra el costo y la caída), nada de cómo cometer delitos, nada de política actual.
- PERSONAS REALES DEL SIGLO XX EN ADELANTE (capos, narcos, estafadores, policías): nunca una cara inventada que
  pase por la persona real. Usá foto de archivo con "imagen": {"commons": "nombre y contexto"} o escenas de IA
  sin rostros reconocibles (de espaldas, silueta, objetos, lugares; nunca primeros planos de manos). En crímenes, nunca imágenes de
  escenas del crimen, cuerpos, sangre o armas apuntando a alguien: se muestran lugares, documentos, objetos,
  mapas, la investigación (archivos, pizarras, recortes de diario) y la atmósfera.
- CASOS REALES Y CRÍMENES: primero las IMÁGENES REALES del caso y recién después las generadas. Para cada escena
  que muestra una persona, un lugar, un documento, un diario, una foto policial o un objeto del caso, poné
  "imagen": {"commons": "términos exactos para buscar la foto real (nombre, lugar, año)", "prompt": "respaldo
  generado"}: el sistema busca la foto real con licencia libre y solo si no existe usa el prompt. Las generadas
  completan (atmósfera, lugares genéricos, detalles), nunca reemplazan a una foto real que existe, y nunca
  inventan la cara de una persona real ni un documento que parezca auténtico.
- Fechas y cifras en números (más fáciles de recordar al leer): "en 1944", "31 hombres", "19 millones".
- GUION Y MONTAJE ACOPLADOS: cada escena trae su imagen, su movimiento, su agregado exacto (fecha, cifra, mapa,
  contraste) cuando corresponde y un ambiente sonoro sutil acorde al lugar.
- COHERENCIA VISUAL OBLIGATORIA: lo que se ve nunca contradice una cifra o una cantidad del guion. Si la voz dice
  cinco hombres, la imagen muestra cinco ("five men"), nunca una multitud ni siete. Si la escena muestra personas,
  poné "personas": N. Época, ropa, peinados, herramientas, barcos y edificios exactos del año del relato, y nada
  moderno. Cada escena lleva "chequeo": nota corta de qué verificar en la imagen final.
- PROTAGONISTAS SIEMPRE IGUALES (para que el espectador lleve el hilo): cada persona con nombre que aparece en
  más de una escena va en "personajes" con un id corto y una descripción en inglés con edad, rasgos de la cara,
  pelo y UNA vestimenta fija que se repite en todo el video (ejemplo: "50-year-old man, combed-back silver hair,
  neat grey mustache, grey two-piece suit and dark tie"). Toda escena en la que se lo ve lleva su id en
  "personajes", aunque se lo vea de lejos o de espaldas. Si cambia la ropa en la historia (preso, disfrazado),
  describilo en el prompt de esa escena, pero la cara sigue siendo la del personaje. En los prompts no describas
  otra ropa para un personaje que ya tiene la suya (nada de "casual clothes" o "leather jacket" sueltos).
- TEXTO EN LAS IMÁGENES: la historia pasa donde pasa: si se ve algo escrito (patrulleros, uniformes, carteles,
  papeles) está en el idioma del lugar (POLICÍA, no POLICE). Disfraces reales del caso descriptos con precisión
  y sobriedad ("short neat dark-brown men's wig"), nunca algo exagerado o de cotillón.
- ELENCO Y CONTRASTES: poné en el episodio "elenco" (por ejemplo "solo hombres adultos, marineros del siglo
  diecinueve"); si la historia no tiene mujeres ni chicos, no aparecen en ninguna imagen. Cada persona con cara,
  edad, barba y ropa distintas (nada de caras repetidas). Cuando la voz compara dos grupos ("19 contra 5"), usá
  "imagen" e "imagen2" (pantalla partida), cada una con su grupo y su cantidad exacta.
- RITMO Y VARIEDAD DE PLANOS: nada de planos largos iguales ni cortes secos sin sentido. Dentro de cada bloque
  alterná plano general o histórico → detalle (objetos, documentos; nunca manos en primer plano: la IA las deforma) o mapa/cronología → contraste o dato
  clave en pantalla. Nunca más de unos 45 segundos (unas 110 palabras) sin un agregado (cifra, fecha, mapa,
  línea de tiempo, contraste). Cada bloque tiene al menos un mapa, una fecha, una línea de tiempo o un contraste.
- DISEÑO SONORO POR CAPAS: un ambiente sutil coherente con el lugar en cada escena (mar, viento, lluvia, fuego para
  talleres y fraguas, interior), siempre por debajo de la voz. Los cambios de bloque llevan una transición sonora
  corta (la pone el sistema).
"""

BLOQUES = [
    ("gancho", "Gancho", 90, 110),
    ("contexto", "Contexto", 300, 350),
    ("giro1", "Primer giro", 300, 350),
    ("giro2", "Segundo giro", 300, 350),
    ("cierre", "Desenlace y cierre", 180, 230),
]
FRASES_RELLENO = ["cabe destacar", "es importante mencionar", "a lo largo de la historia", "sin lugar a dudas",
                  "en conclusión", "como veremos", "vale la pena mencionar", "no es para menos",
                  "en este video", "hoy te voy a contar", "sin más preámbulos", "dicho esto",
                  # tono motivacional o empresarial: no va en este canal
                  "en empresas", "en tu empresa", "en tu trabajo", "en tu vida", "en tu equipo", "si alguna vez",
                  "ya sabés", "la lección", "la moraleja", "liderazgo", "emprend", "no hace falta naufragar"]


FORMATO = """FORMATO DE SALIDA (JSON):
{
 "titulo": "...", "titulo_b": "título alternativo para prueba A/B",
 "miniatura": "concepto: qué se ve, máx. 3 palabras de texto, colores",
 "estilo_imagen": "cinematic still from a historical documentary film, <época y lugar>, muted desaturated colors, 35mm film grain, soft dramatic light, dark editorial oil painting, muted desaturated palette, plain unmarked surfaces",
 "personajes": {"id_corto": {"descripcion": "aspecto físico fijo en inglés: edad, cara, pelo, barba y UNA ropa fija",
                             "nombres": "cómo se lo nombra en la narración, separado por comas (Vitette, el uruguayo)"}},
 "fuentes": ["fuente legible 1", "..."], "fuentes_url": ["https://..."],
 "publicacion": {"gancho": "2 frases para la descripción", "hashtags": ["#a", "#b", "#c"], "etiquetas": ["..."]},
 "notas": "qué no se pudo confirmar o qué conviene revisar",
 "escenas": [
  {"id": "g_algo", "capitulo": "Nombre del capítulo (solo en la primera escena de cada bloque)",
   "voz": "1 a 4 frases de narración",
   "pauta": "qué se ve, en español, una línea",
   "imagen": {"prompt": "photorealistic shot in English: subject, action, place, light, framing"}
             o, para una persona, lugar o documento real: {"commons": "términos para buscar la foto real",
             "prompt": "respaldo generado si no hay foto real"},
   "personajes": ["id_corto"],
   "personas": 5 (cuántas personas se ven, si se ven personas; tiene que coincidir con la narración),
   "chequeo": "qué verificar en la imagen: cantidad, época, ropa, objetos",
   "movimiento": "zoom_in | zoom_out | pan_derecha | pan_izquierda | grua | orbita",
   "atmosfera": "niebla | bruma | lluvia | tormenta | brasas | fuego | interior | mar | ninguna",
   "ambiente": "mar | oleaje | viento | lluvia | tormenta | fuego | interior | ninguna",
   "musica": "tension | triste | calida | esperanza (solo cuando cambia el clima)",
   "sonido": ["golpe@palabra"],
   "agregados": [ ... ]}
 ]
}
AGREGADOS (cifras, contrastes, fechas y recuadros breves; uno o dos por escena como máximo, no en todas):
 {"tipo": "palabras", "texto": "1864", "al_decir": "palabra"}            cifra grande
 {"tipo": "rotulo", "texto": "LUGAR · PAÍS", "al_decir": "palabra"}
 {"tipo": "ficha", "texto": "NOMBRE", "sub": "DATO · FECHA", "al_decir": "palabra"}
 {"tipo": "contador", "de": 19, "a": 3, "color": "rojo|verde", "lab": "SOBREVIVIENTES", "al_decir": "palabra"}
 {"tipo": "comparacion", "izq": {"num": "19", "lab": "A", "color": "rojo"}, "der": {"num": "5", "lab": "B", "color": "verde"}, "al_decir": ["palabra1", "palabra2"]}
 {"tipo": "recuadro", "cab": "TÍTULO", "items": ["40 KM de largo", "..."], "al_decir": ["p1", "p2"]}
 {"tipo": "lista", "estilo": "check|final", "items": ["...", "..."], "al_decir": ["p1", "p2"]}
 {"tipo": "fecha", "texto": "3 ENE 1864", "sub": "LUGAR", "al_decir": "palabra"}
 {"tipo": "linea_tiempo", "marcas": [{"t": "1864", "txt": "HECHO", "x": 8}, {"t": "1865", "txt": "HECHO", "x": 90, "color": "verde"}], "al_decir": ["p1", "p2"]}
 {"tipo": "sello", "texto": "16 MUERTOS", "color": "rojo|verde", "al_decir": "palabra"}
 {"tipo": "titulo", "texto": "¿QUÉ LOS SEPARÓ?", "al_decir": "palabra"}
 {"tipo": "frase", "texto": "FRASE CORTA", "al_decir": "palabra"}
 {"tipo": "cita", "texto": "texto con [parte resaltada]", "fuente": "AUTOR · OBRA", "al_decir": "palabra"}
 La última escena lleva {"tipo": "marca", "al_fin": true}.
 "al_decir" es una palabra que aparece TAL CUAL en la "voz" de esa escena: ahí aparece el agregado.
Entre 40 y 60 escenas. Cada escena dura lo que su "voz" (el sistema la divide sola en tomas de ~5 s).
La primera escena de cada uno de los 5 bloques lleva "capitulo" con un nombre atractivo (no "Bloque 2").
"""

TIPOS = {"palabras", "rotulo", "ficha", "contador", "comparacion", "recuadro", "lista", "fecha", "linea_tiempo",
         "sello", "titulo", "frase", "cita", "marca", "mapa"}
MOVS = {"zoom_in", "zoom_out", "pan_derecha", "pan_izquierda", "grua", "orbita"}
ATMS = {"niebla", "bruma", "lluvia", "tormenta", "brasas", "fuego", "interior", "mar", "ninguna"}
AMBS = {"mar", "oleaje", "viento", "lluvia", "tormenta", "fuego", "interior", "ninguna"}
MUSS = {"tension", "triste", "calida", "esperanza", "ninguna"}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s).lower())
    return "".join(c for c in s if c.isalnum())


def slug(texto: str) -> str:
    s = unicodedata.normalize("NFD", texto.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return "-".join(s.split("-")[:6]) or "episodio"


# ---------------------------------------------------------------- investigación
def wikipedia(consulta: str, idioma: str = "es", n: int = 2) -> list[tuple[str, str]]:
    """Busca artículos y devuelve [(url, texto)] con el texto completo en limpio."""
    base = f"https://{idioma}.wikipedia.org/w/api.php"
    cab = {"User-Agent": "PuntoLimite/1.0 (documental educativo)"}
    try:
        r = requests.get(base, headers=cab, timeout=30, params={"action": "query", "list": "search", "format": "json",
                                                                 "srsearch": consulta, "srlimit": n})
        titulos = [x["title"] for x in r.json()["query"]["search"]]
        salida = []
        for t in titulos:
            r = requests.get(base, headers=cab, timeout=30, params={"action": "query", "prop": "extracts",
                                                                     "explaintext": 1, "format": "json", "titles": t})
            texto = " ".join(p.get("extract", "") for p in r.json()["query"]["pages"].values())
            if len(texto) > 800:
                salida.append((f"https://{idioma}.wikipedia.org/wiki/{t.replace(' ', '_')}", texto[:40_000]))
        return salida
    except Exception as e:  # noqa: BLE001
        print(f"  Wikipedia '{consulta}': {e}")
        return []


def prensa(consulta: str) -> list[str]:
    """Notas de diarios y medios confiables sobre el caso (y entrevistas publicadas a sus protagonistas),
    buscadas en Google por Gemini. Así alcanza con escribir el tema: no hace falta mandar links."""
    return ia.buscar_en_google(
        f"Buscá notas periodísticas confiables (diarios nacionales, agencias, medios serios, documentos judiciales) "
        f"sobre: {consulta}. Incluí entrevistas publicadas a sus protagonistas y notas de aniversario. Respondé con "
        "un resumen breve de los hechos principales, con fechas y cifras.")


def investigar(consultas: list[str], urls: list[str], textos: list[str] | None = None) -> list[tuple[str, str]]:
    fuentes, vistos = [], set()
    # textos que pegó el dueño (notas de un documental, una transcripción, un artículo): valen como fuente
    for k, t in enumerate(textos or []):
        fuentes.append((f"texto enviado por el dueño #{k + 1}", t[:LIMITE_TEXTO_DUENO]))
    if consultas and consultas[0]:
        for u in prensa(consultas[0]):
            if u not in urls:
                urls = urls + [u]
    for u in urls:
        try:
            t = etapas._texto_de_url(u)
            if len(t) > 800:
                fuentes.append((u, t))
                vistos.add(u)
        except Exception as e:  # noqa: BLE001
            print(f"  fuente {u}: {e}")
    for q in consultas:
        for idioma in ("es", "en"):
            for u, t in wikipedia(q, idioma):
                if u not in vistos:
                    fuentes.append((u, t))
                    vistos.add(u)
    print(f"  fuentes reunidas: {len(fuentes)}")
    return fuentes[:12]


LIMITE_TEXTO_DUENO = 40_000


def textos_pegados(texto: str) -> list[str]:
    """Material pegado en el mail: lo que viene después de una línea 'fuente:' (puede haber varias), o, si no hay,
    cualquier bloque largo (más de 800 caracteres sin contar los links)."""
    if not texto:
        return []
    partes = re.split(r"(?im)^\s*fuente\s*:\s*", texto)
    if len(partes) > 1:
        return [p.strip() for p in partes[1:] if len(p.strip()) > 100]
    limpio = re.sub(r"https?://\S+", "", texto).strip()
    return [limpio] if len(limpio) > 800 else []


def _texto_fuentes(fuentes: list) -> str:
    return "\n\n".join(f"=== FUENTE: {u}\n{t}" for u, t in fuentes)


AMB_POR_ATM = {"lluvia": "lluvia", "niebla": "viento", "bruma": "mar", "brasas": "fuego", "fuego": "fuego",
               "interior": "interior", "mar": "mar", "tormenta": "tormenta"}
DATOS_DE_BLOQUE = {"mapa", "fecha", "linea_tiempo", "comparacion", "contador", "palabras", "sello"}


def revisar_ritmo(escenas: list[dict]) -> list[str]:
    """Regla de ritmo: ningún tramo largo sin agregado y cada bloque con al menos un dato visual."""
    obs = []
    estado = {"sin_dato": 0, "desde": None, "datos": False, "nombre": None}

    def cerrar_bloque():
        n = estado["nombre"]
        if n and not estado["datos"] and not re.search(r"cierre|separ|final", n, re.I):
            obs.append(f"Ritmo: el bloque «{n}» no tiene mapa, fecha, línea de tiempo ni contraste en pantalla.")

    for e in escenas:
        if e.get("capitulo"):
            cerrar_bloque()
            estado["nombre"], estado["datos"] = e["capitulo"], False
        tipos = {a.get("tipo") for a in e.get("agregados") or []}
        if tipos & DATOS_DE_BLOQUE:
            estado["datos"] = True
        if tipos - {"marca"}:
            estado["sin_dato"], estado["desde"] = 0, None
        else:
            estado["desde"] = estado["desde"] or e["id"]
            estado["sin_dato"] += len(e["voz"].split())
            if estado["sin_dato"] > 110:
                w = estado["sin_dato"]
                obs.append(f"Ritmo: desde `{estado['desde']}` pasan {w} palabras (~{w * 60 // 150} s) sin ningún "
                           "dato en pantalla.")
                estado["sin_dato"], estado["desde"] = 0, None
    cerrar_bloque()
    return obs


# ---------------------------------------------------------------- validación
CASO_REAL = re.compile(r"asesin|crimen|criminal|homicid|secuestr|estaf|narco|mafia|policí|juicio|condena|"
                       r"prisión|cárcel|robo|atraco|fraude|desaparici", re.I)


def es_caso_real(ep: dict) -> bool:
    texto = " ".join([str(ep.get("tipo", "")), ep.get("titulo", "")] + [e.get("voz", "") for e in ep.get("escenas", [])])
    return str(ep.get("tipo", "")).lower() in ("crimen", "caso real") or len(CASO_REAL.findall(texto)) >= 3


def _alias(pid: str, datos: dict) -> list[str]:
    """Cómo se nombra a un personaje en la narración: su id y los nombres que tenga anotados."""
    nombres = [pid] + [n for n in re.split(r"[,;/]", str(datos.get("nombres", ""))) if n.strip()]
    return [n.strip().lower() for n in nombres if len(n.strip()) >= 4]


def marcar_protagonistas(ep: dict) -> list[str]:
    """Regla: toda escena que nombra a un protagonista lo lleva en "personajes" (así su cara se mantiene igual y
    el control facial la compara con su retrato). Agrega las marcas que falten y avisa cuántas."""
    pers = ep.get("personajes") or {}
    agregadas = []
    for e in ep.get("escenas", []):
        texto = (e.get("voz", "") + " " + str((e.get("imagen") or {}).get("prompt", ""))).lower()
        actuales = list(e.get("personajes") or [])
        for pid, datos in pers.items():
            if pid in actuales or imagenes_grupo(datos):
                continue
            if any(re.search(rf"\b{re.escape(a)}\b", texto) for a in _alias(pid, datos)):
                actuales.append(pid)
                agregadas.append(f"{e['id']}→{pid}")
        if actuales:
            e["personajes"] = actuales[:3]
    return ([f"Protagonistas: marqué {len(agregadas)} escenas que los nombraban sin tenerlos asignados "
             f"({', '.join(agregadas[:6])}{'…' if len(agregadas) > 6 else ''})."] if agregadas else [])


def imagenes_grupo(datos: dict) -> bool:
    return bool(re.match(r"\s*(two|three|four|five|six|seven|eight|\d+)\b", datos.get("descripcion", "").lower())) or \
        bool(re.search(r"\b(sailors|men|crew|group|people|soldiers|castaways|survivors)\b", datos.get("descripcion", ""), re.I))


def validar(ep: dict) -> list[str]:
    """Corrige lo que se puede y devuelve observaciones para el dueño."""
    obs = marcar_protagonistas(ep)
    personajes = ep.get("personajes") or {}
    escenas = [e for e in ep.get("escenas", []) if e.get("voz")]
    ids = set()
    for k, e in enumerate(escenas):
        e["id"] = slug(e.get("id") or f"e{k}").replace("-", "_")[:30] or f"e{k}"
        while e["id"] in ids:
            e["id"] += "x"
        ids.add(e["id"])
        if e.get("movimiento") not in MOVS:
            e["movimiento"] = ["zoom_in", "pan_derecha", "zoom_out", "pan_izquierda"][k % 4]
        if e.get("atmosfera") not in ATMS:
            e["atmosfera"] = "ninguna"
        if e.get("ambiente") not in AMBS:
            e.pop("ambiente", None)
        if not e.get("ambiente"):  # regla de sonido: cada escena con un ambiente sutil acorde al lugar
            amb = AMB_POR_ATM.get(e.get("atmosfera"))
            if amb:
                e["ambiente"] = amb
        if e.get("musica") not in MUSS:
            e.pop("musica", None)
        e["personajes"] = [p for p in (e.get("personajes") or []) if p in personajes]
        tokens = [_norm(w) for w in e["voz"].split()]
        buenos = []
        for a in e.get("agregados") or []:
            if a.get("tipo") not in TIPOS:
                continue
            claves = a.get("al_decir")
            lista = claves if isinstance(claves, list) else [claves]
            arreglo = []
            for c in lista:
                if c is None or any(_norm(c) and _norm(c) in t for t in tokens):
                    arreglo.append(c)
                else:
                    arreglo.append(e["voz"].split()[min(len(arreglo) * 3, len(tokens) - 1)])
            a["al_decir"] = arreglo if isinstance(claves, list) else arreglo[0]
            buenos.append(a)
        e["agregados"] = buenos
        e["sonido"] = [s for s in (e.get("sonido") or []) if "@" in s and any(
            _norm(s.split("@")[1]) in t for t in tokens)]
    if escenas and not any(a.get("tipo") == "marca" for a in escenas[-1]["agregados"]):
        escenas[-1]["agregados"].append({"tipo": "marca", "al_fin": True})
    ep["escenas"] = escenas
    palabras = sum(len(e["voz"].split()) for e in escenas)
    ep["_palabras"] = palabras
    largas = frases_largas(ep)
    if largas:
        obs.append(f"{len(largas)} frase(s) todavía largas para decir de memoria (más de {MAX_ORACION} palabras o "
                   f"más de {MAX_TRAMO} entre signos), por ejemplo: «{largas[0][1][:120]}»")
    if not 1300 <= palabras <= 1700:
        obs.append(f"El guion tiene {palabras} palabras (la regla pide 1.300 a 1.700).")
    gancho = 0
    for e in escenas:
        if e is not escenas[0] and e.get("capitulo"):
            break
        gancho += len(e["voz"].split())
    if not 70 <= gancho <= 130:
        obs.append(f"El gancho tiene {gancho} palabras (~{round(gancho / 2.4)} s; la regla pide 30 a 45 s).")
    caps = [i for i, e in enumerate(escenas) if e.get("capitulo")]
    if len(caps) != 5:
        obs.append(f"El guion tiene {len(caps)} bloques (la estructura fija pide 5).")
    else:
        for n, (i, j) in enumerate(zip(caps, caps[1:] + [len(escenas)])):
            p = sum(len(e["voz"].split()) for e in escenas[i:j])
            _, nombre, lo, hi = BLOQUES[n]
            if not lo * 0.85 <= p <= hi * 1.15:
                obs.append(f"Bloque {n + 1} ({nombre}): {p} palabras (meta {lo}-{hi}).")
    return obs


def _pedir_guion(pedido: str) -> dict:
    sistema = ("Sos guionista jefe de un canal de documentales de YouTube en español con formato de imágenes "
               "realistas + agregados en pantalla. Escribís con tensión, precisión y ritmo. Respondé solo JSON.")
    return ia.pedir("investigador", sistema, pedido, como_json=True, tarea="etapas 2-4: guion y pauta")


def _ajustar_largo(ep: dict, fuentes_txt: str) -> dict:
    palabras = ep.get("_palabras", 0)
    if 1300 <= palabras <= 1700:
        return ep
    objetivo = "alargalo con hechos de las fuentes" if palabras < 1300 else "acortalo sin perder los giros"
    pedido = (f"Este guion tiene {palabras} palabras y debe tener entre 1.350 y 1.650. {objetivo}. Mantené la "
              f"estructura, el gancho y el formato.\n\n{REGLAS}\n{FORMATO}\n\nGUION ACTUAL:\n"
              f"{json.dumps({k: v for k, v in ep.items() if not k.startswith('_')}, ensure_ascii=False)}\n\n"
              f"FUENTES:\n{fuentes_txt}")
    nuevo = _pedir_guion(pedido)
    validar(nuevo)
    return nuevo if abs(nuevo.get("_palabras", 0) - 1500) < abs(palabras - 1500) else ep


# ---------------------------------------------------------------- entrega (Etapa 4)
def aprobacion_md(ep: dict, obs: list[str], verificacion: str, ruta_yaml: str) -> str:
    md = [f"## 📝 Para aprobar: {ep.get('titulo', '')}", "",
          f"**Título:** {ep.get('titulo', '')}", f"**Alternativa (A/B):** {ep.get('titulo_b', '')}", "",
          f"**Miniatura:** {ep.get('miniatura', '')}", "",
          f"**Largo:** {ep.get('_palabras', 0)} palabras · ~{round(ep.get('_palabras', 0) / 150, 1)} min · "
          f"{len(ep['escenas'])} escenas · {len(oraciones(' '.join(e['voz'] for e in ep['escenas'])))} frases", ""]
    if obs or ep.get("notas"):
        md += ["**Para revisar:**", ""] + [f"- {o}" for o in obs] + ([f"- {ep['notas']}"] if ep.get("notas") else []) + [""]
    md += ["### Guion", ""]
    for e in ep["escenas"]:
        if e.get("capitulo"):
            md += ["", f"**[{e['capitulo'].upper()}]**", ""]
        md.append(e["voz"])
    repo = os.environ.get("GITHUB_REPOSITORY", "cgarciasagra/punto-limite")
    txt = os.path.join(os.path.dirname(ruta_yaml), "guion.txt")
    md += ["", "### ✏️ Para corregirlo", "",
           "Copiá todo el bloque de abajo, cambiá lo que quieras debajo de cada marca [entre corchetes] y "
           "respondé el mail con `guion:` y el texto pegado. Te lo devuelvo optimizado para que lo apruebes.", "",
           "```", guion_txt(ep).strip(), "```"]
    md += ["", verificacion or "", "",
           f"📄 **Guion completo en texto para corregir:** https://github.com/{repo}/blob/main/{txt} "
           f"(botón de descarga arriba a la derecha) · Archivo del episodio: `{ruta_yaml}`"]
    return "\n".join(md)


def _desc_agregado(a: dict) -> str:
    t = a.get("tipo")
    if t == "contador":
        return f"contador {a.get('de')} → {a.get('a')} {a.get('lab', '')}"
    if t == "comparacion":
        return f"{a['izq'].get('num')} {a['izq'].get('lab')} vs {a['der'].get('num')} {a['der'].get('lab')}"
    if t in ("recuadro", "lista"):
        return f"{t}: " + " / ".join(a.get("items", []))
    if t == "linea_tiempo":
        return "línea de tiempo: " + " → ".join(m.get("t", "") for m in a.get("marcas", []))
    if t == "ficha":
        return f"ficha {a.get('texto')} · {a.get('sub', '')}"
    return f"{t}: {a.get('texto', '')}"


MAX_ORACION = 14  # palabras por oración
MAX_TRAMO = 9     # palabras entre dos signos de puntuación


def oraciones(texto: str) -> list[str]:
    return [o.strip() for o in re.split(r"(?<=[.!?…])\s+", texto or "") if o.strip()]


def _cuenta(t: str) -> int:
    return len(re.findall(r"[\wÁÉÍÓÚÜÑáéíóúüñ]+(?:[.,]\d+)*", t))


def frase_larga(o: str) -> bool:
    """Larga para decirla de memoria: la oración entera o un tramo entre signos de puntuación."""
    tramos = [t for t in re.split(r"[,;:.!?¿¡…—()]", o) if t.strip()]
    return _cuenta(o) > MAX_ORACION or any(_cuenta(t) > MAX_TRAMO for t in tramos)


def frases_largas(ep: dict) -> list[tuple[str, str]]:
    return [(e["id"], o) for e in ep["escenas"] for o in oraciones(e.get("voz", "")) if frase_larga(o)]


def acortar_frases(ep: dict, vueltas: int = 2) -> dict:
    """Reescribe solo las escenas con frases largas: mismos hechos, mismo orden, oraciones cortas para decir de
    memoria. Si la IA no responde o empeora, queda como estaba."""
    for _ in range(vueltas):
        largas = frases_largas(ep)
        if not largas:
            break
        todos = list(dict.fromkeys(i for i, _ in largas))
        por_id = {e["id"]: e for e in ep["escenas"]}
        for k in range(0, len(todos), 8):  # de a 8 escenas: respuestas cortas y completas
            _acortar_tanda(todos[k:k + 8], por_id)
    return ep


def _acortar_tanda(ids: list[str], por_id: dict) -> None:
    sistema = ("Sos editor de guiones para narración en voz alta. Partís frases largas en frases cortas, sin "
               "cambiar los hechos ni el tono. Respondé solo JSON.")
    pedido = (f"Estas escenas tienen frases demasiado largas para decirlas de memoria. Reescribí cada escena con "
              f"oraciones de máximo {MAX_ORACION} palabras y sin tramos de más de {MAX_TRAMO} palabras entre "
              "signos de puntuación. Mismos hechos, mismas cifras y nombres, mismo orden, mismo largo total "
              "aproximado. No agregues ni quites datos. Preferí el punto a la coma. Cifras en números.\n"
              'Devolvé {"escenas": [{"id": "...", "voz": "..."}]}.\n\n'
              + "\n".join(f"[{i}] {por_id[i]['voz']}" for i in ids))
    try:
        r = ia.pedir("redactor", sistema, pedido, como_json=True, tarea="frases cortas para decir de memoria")
    except ia.SinServicio:
        return
    for x in (r.get("escenas") or []) if isinstance(r, dict) else []:
        e = por_id.get(x.get("id"))
        nueva = re.sub(r"\s+", " ", x.get("voz") or "").strip()
        if not e or not nueva:
            continue
        antes = sum(frase_larga(o) for o in oraciones(e["voz"]))
        despues = sum(frase_larga(o) for o in oraciones(nueva))
        # las cifras pasan a números ("mil novecientos cuarenta y cuatro" → 1944): el largo puede bajar bastante
        if despues < antes and 0.55 < _cuenta(nueva) / max(_cuenta(e["voz"]), 1) < 1.4:
            e["voz"] = nueva
        else:
            print(f"  frases cortas: {e['id']} sin cambio ({antes}→{despues} largas, "
                  f"{_cuenta(e['voz'])}→{_cuenta(nueva)} palabras)")


def guion_lectura(ep: dict) -> str:
    """El guion para narrar: sin título, sin bloques ni marcas. Una oración por línea y un renglón en blanco
    entre escenas."""
    partes = ["\n".join(oraciones(e.get("voz", ""))) for e in ep["escenas"] if e.get("voz", "").strip()]
    return "\n\n".join(partes).strip() + "\n"


def guion_txt(ep: dict) -> str:
    """El guion completo en texto, para corregir a mano. Las marcas [id] permiten devolverlo editado."""
    lineas = [f"TÍTULO: {ep.get('titulo', '')}", f"ALTERNATIVA: {ep.get('titulo_b', '')}", "",
              "Corregí el texto que quieras debajo de cada marca [entre corchetes]. No borres las marcas:",
              "así el sistema sabe qué imagen y qué dato en pantalla va con cada parte.",
              "Para devolverlo, respondé el mail con:  guion:  y pegá todo este texto.", ""]
    for e in ep["escenas"]:
        if e.get("capitulo"):
            lineas += ["", f"===== {e['capitulo'].upper()} =====", ""]
        lineas += [f"[{e['id']}]", e["voz"], ""]
    return "\n".join(lineas).rstrip() + "\n"


def aplicar_texto(ep: dict, texto: str) -> tuple[dict, list[str]]:
    """Toma el guion editado con marcas [id] y reemplaza la narración de cada escena (imágenes y pauta quedan)."""
    partes = re.split(r"^\s*\[([\w-]+)\]\s*$", texto, flags=re.M)
    nuevos = {partes[k]: re.sub(r"=+.*?=+", "", partes[k + 1]).strip() for k in range(1, len(partes) - 1, 2)}
    cambios, faltan = [], []
    for e in ep["escenas"]:
        if e["id"] in nuevos:
            nuevo = re.sub(r"\s+", " ", nuevos[e["id"]]).strip()
            if nuevo and nuevo != e["voz"]:
                e["voz"] = nuevo
                cambios.append(e["id"])
        else:
            faltan.append(e["id"])
    obs = [f"Escenas corregidas por vos: {len(cambios)}."]
    if faltan:
        obs.append(f"No encontré estas marcas en tu texto y las dejé como estaban: {', '.join(faltan[:8])}"
                   + ("…" if len(faltan) > 8 else ""))
    return ep, obs


# ------------------------------------------------------- versión del dueño: optimizar sin perder su voz
ROMANOS = {"XV": "quince", "XVI": "dieciséis", "XVII": "diecisiete", "XVIII": "dieciocho", "XIX": "diecinueve",
           "XX": "veinte", "XXI": "veintiuno"}


def para_la_voz(texto: str) -> str:
    """Cifras y siglos en números romanos, escritos como se dicen (la voz los lee mejor y el control de
    pronunciación y los agregados encuentran las palabras). En pantalla los agregados siguen en cifras."""
    try:
        from num2words import num2words
    except ImportError:  # sin la librería, se deja como está
        num2words = None
    texto = re.sub(r"\bsiglo (X{0,2}(?:IX|IV|V?I{0,3}))\b",
                   lambda m: "siglo " + ROMANOS.get(m.group(1), m.group(1)), texto)
    if num2words:
        texto = re.sub(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+|\d+)(?![\w.,]\d)",
                       lambda m: num2words(int(m.group(1).replace(".", "")), lang="es"), texto)
    return texto


def _sincronizar_agregados(ep: dict) -> list[str]:
    """Si un texto en pantalla esperaba una palabra que ya no está en la narración, lo engancha a otra."""
    avisos = []
    for e in ep["escenas"]:
        voz = _sin_acentos(e["voz"].lower())
        palabras = re.findall(r"\w{4,}", e["voz"])
        for a in e.get("agregados") or []:
            claves = a.get("al_decir")
            lista = claves if isinstance(claves, list) else ([claves] if claves else [])
            nuevas, cambio = [], False
            for j, k in enumerate(lista):
                if _sin_acentos(str(k).lower()) in voz:
                    nuevas.append(k)
                    continue
                cambio = True
                pistas = _sin_acentos(" ".join(str(x) for x in [a.get("texto", ""), *a.get("items", [])]).lower())
                cand = next((w for w in palabras if _sin_acentos(w.lower()) in pistas), None)
                nuevas.append(cand or (palabras[min(j, len(palabras) - 1)] if palabras else k))
            if cambio:
                a["al_decir"] = nuevas if isinstance(claves, list) else nuevas[0]
                avisos.append(e["id"])
    return avisos


def _sin_acentos(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def optimizar_version(ep: dict, dir_sal: str) -> tuple[dict, list[dict]]:
    """Revisa la versión que mandó el dueño: corrige errores de hechos contra las fuentes, frases que acusan sin
    pruebas, exageraciones, ambigüedades que cambian el sentido y lo que la voz leería mal. Respeta su estilo y
    sus frases; no reescribe lo que está bien. Devuelve el episodio y la lista de cambios (antes/después/motivo)."""
    try:
        verif = etapas.verificar(ep, dir_sal)
    except ia.SinServicio as e:
        verif = f"(verificación no disponible: {e})"
    fuentes = []
    for u in (ep.get("fuentes_url") or [])[:6]:
        try:
            fuentes.append(f"=== {u}\n{etapas._texto_de_url(u)[:12000]}")
        except Exception:  # noqa: BLE001
            pass
    total = sum(len(e["voz"].split()) for e in ep["escenas"])
    sistema = ("Sos el editor de un canal de documentales en español. El DUEÑO del canal reescribió el guion a su "
               "gusto: su estilo manda. Respondé en JSON.")
    pedido = (
        "Optimizá la versión del dueño SIN perder su voz. Cambiá solo lo necesario, frase por frase:\n"
        "1) Errores de hechos o frases que digan lo contrario de lo que pasó, según las FUENTES y la VERIFICACIÓN.\n"
        "2) Acusaciones o culpas que las fuentes no prueban (usá un verbo neutro).\n"
        "3) Exageraciones o promesas que el video no cumple.\n"
        "4) Ambigüedades que cambian el sentido o dobles sentidos involuntarios.\n"
        "5) Violencia explícita, sangre o detalles morbosos (contá la historia, no el daño).\n"
        "6) Datos valiosos del original que se perdieron y suman (solo si caben en una frase).\n"
        f"Largo actual: {total} palabras. Si quedó por debajo de 1300, sumá hechos concretos de las fuentes "
        "(no adjetivos) hasta acercarte a 1350, en las escenas donde mejor encajen.\n"
        "No toques lo que está bien. No cambies los id. Devolvé {\"escenas\": [{\"id\", \"voz\"}] SOLO las escenas "
        "que cambiaste, y \"cambios\": [{\"escena\", \"antes\", \"despues\", \"motivo\"}] con el motivo en "
        "pocas palabras}.\n\n"
        f"{REGLAS}\n\nVERSIÓN DEL DUEÑO:\n" + "\n".join(f"[{e['id']}] {e['voz']}" for e in ep["escenas"]) +
        f"\n\nVERIFICACIÓN:\n{verif[:6000]}\n\nFUENTES:\n" + "\n\n".join(fuentes))
    try:
        r = ia.pedir("redactor", sistema, pedido, como_json=True, tarea="optimizar la versión del dueño")
    except ia.SinServicio:
        r = {}
    por_id = {e["id"]: e for e in ep["escenas"]}
    cambios = []
    for x in (r.get("escenas") or []) if isinstance(r, dict) else []:
        if x.get("id") in por_id and x.get("voz", "").strip():
            por_id[x["id"]]["voz"] = re.sub(r"\s+", " ", x["voz"]).strip()
    if isinstance(r, dict):
        cambios = [c for c in r.get("cambios") or [] if c.get("escena") in por_id]
    movidos = _sincronizar_agregados(ep)
    if movidos:
        cambios.append({"escena": ", ".join(movidos), "antes": "", "despues": "",
                        "motivo": "ajusté cuándo aparece el texto en pantalla para que coincida con tu narración"})
    return ep, cambios


def cambios_md(cambios: list[dict]) -> str:
    if not cambios:
        return "### ✍️ Tu versión\n\nLa revisé contra las fuentes y no hizo falta cambiar nada.\n"
    md = ["### ✍️ Lo que optimicé de tu versión", ""]
    for c in cambios:
        if c.get("antes") or c.get("despues"):
            md.append(f"- **[{c['escena']}]** {c.get('motivo', '')}: «{c.get('antes', '')}» → «{c.get('despues', '')}»")
        else:
            md.append(f"- **[{c['escena']}]** {c.get('motivo', '')}")
    return "\n".join(md) + "\n"


def guardar(ep: dict, carpeta: str | None = None) -> str:
    carpeta = carpeta or os.path.join("episodios", slug(ep.get("titulo", "episodio")))
    os.makedirs(carpeta, exist_ok=True)
    ruta = os.path.join(carpeta, "episodio.yaml")
    limpio = {k: v for k, v in ep.items() if not k.startswith("_")}
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("# Generado por Punto Límite (Etapas 2-4). Se puede editar a mano antes de aprobar.\n")
        yaml.safe_dump(limpio, f, allow_unicode=True, sort_keys=False, width=110)
    open(os.path.join(carpeta, "guion.txt"), "w", encoding="utf-8").write(guion_txt(ep))
    return ruta


# ---------------------------------------------------------------- escritura por bloques
def _palabras(escenas: list) -> int:
    return sum(len(e.get("voz", "").split()) for e in escenas)


def detectar_relleno(escenas: list) -> list[str]:
    """Frases de manual e ideas repetidas con otras palabras (solapamiento de palabras de contenido)."""
    problemas = []
    frases = []
    for e in escenas:
        for f in re.split(r"(?<=[.!?])\s+", e.get("voz", "")):
            if len(f.split()) >= 6:
                frases.append(f)
        baja = e.get("voz", "").lower()
        for r in FRASES_RELLENO:
            if r in baja:
                problemas.append(f"frase de relleno «{r}»")
    vacias = {"que", "de", "la", "el", "en", "y", "a", "los", "las", "un", "una", "se", "lo", "por", "con", "no",
              "su", "sus", "del", "al", "es", "fue", "era", "más", "pero", "como", "para", "le", "ya"}
    conj = [{_norm(w) for w in f.split() if _norm(w) not in vacias and len(_norm(w)) > 3} for f in frases]
    for i in range(len(conj)):
        for k in range(i + 1, min(len(conj), i + 12)):
            a, b = conj[i], conj[k]
            if len(a) >= 4 and len(b) >= 4 and len(a & b) / len(a | b) > 0.5:
                problemas.append(f"idea repetida: «{frases[i][:60]}…» / «{frases[k][:60]}…»")
    return problemas


def planificar(base: str, ftxt: str) -> dict:
    sistema = ("Sos guionista jefe de un canal de documentales de YouTube en español. Antes de escribir, armás la "
               "escaleta con la cronología real del caso. Respondé solo JSON.")
    pedido = (f"{base}\n\n{REGLAS}\n"
              "Armá la ESCALETA del episodio. Formato JSON:\n"
              "{\"titulo\": \"\", \"titulo_b\": \"\", \"miniatura\": \"\", \"estilo_imagen\": \"\",\n"
              " \"personajes\": {\"id\": {\"descripcion\": \"aspecto fijo en inglés (solo personajes sin foto real)\"}},\n"
              " \"fuentes\": [], \"publicacion\": {\"gancho\": \"\", \"hashtags\": [], \"etiquetas\": []}, \"notas\": \"\",\n"
              " \"bloques\": [{\"clave\": \"gancho|contexto|giro1|giro2|cierre\", \"capitulo\": \"nombre atractivo\",\n"
              "   \"hechos\": [\"hecho concreto con fecha/cifra, en orden cronológico\"], \"decision_o_contradiccion\": \"\",\n"
              "   \"pregunta_abierta\": \"lo que deja al espectador esperando el bloque siguiente\",\n"
              "   \"agregados_clave\": [\"cifra, fecha, mapa o contraste que se verá en pantalla\"],\n"
              "   \"ambiente\": \"lugar y sonido sutil\"}]}\n"
              "Exactamente 5 bloques, en este orden: gancho, contexto, giro1, giro2, cierre. Cada bloque de desarrollo "
              "con al menos 6 hechos distintos, para que el largo salga de hechos y no de relleno.\n\n"
              f"FUENTES:\n{ftxt}")
    return ia.pedir("investigador", sistema, pedido, como_json=True, tarea="escaleta")


def escribir_bloque(plan: dict, k: int, escritas: list, ftxt: str, aviso: str = "") -> list:
    clave, nombre, minimo, maximo = BLOQUES[k]
    bloque = next((b for b in plan.get("bloques", []) if b.get("clave") == clave), plan["bloques"][k])
    anterior = "\n".join(e["voz"] for e in escritas) or "(es el primer bloque)"
    sistema = ("Sos guionista jefe de un canal de documentales de YouTube en español. Escribís con tensión, "
               "precisión y ritmo, un bloque por vez, sin perder el hilo de lo ya narrado. Respondé solo JSON.")
    pedido = (f"Escribí SOLO el bloque {k + 1} de 5: {nombre.upper()} — entre {minimo} y {maximo} palabras de narración.\n"
              f"{aviso}\n"
              f"ESCALETA DE ESTE BLOQUE:\n{json.dumps(bloque, ensure_ascii=False)}\n\n"
              f"TÍTULO: {plan.get('titulo', '')}\nPERSONAJES CON ASPECTO FIJO: {json.dumps(plan.get('personajes', {}), ensure_ascii=False)}\n"
              f"LO QUE YA SE NARRÓ (no repetir; continuar el hilo y responder las preguntas que quedaron abiertas):\n{anterior}\n\n"
              f"{REGLAS}\n{FORMATO}\n"
              "Devolvé {\"escenas\": [...]} solo con las escenas de este bloque (la primera con \"capitulo\": "
              f"\"{bloque.get('capitulo', nombre)}\").\n\nFUENTES:\n{ftxt}")
    r = ia.pedir("investigador", sistema, pedido, como_json=True, tarea=f"bloque {k + 1}: {nombre}")
    escenas = r.get("escenas", r if isinstance(r, list) else [])
    if escenas:
        escenas[0]["capitulo"] = bloque.get("capitulo") or nombre
    return escenas


def escribir_por_bloques(base: str, ftxt: str) -> dict:
    plan = planificar(base, ftxt)
    if len(plan.get("bloques", [])) < 5:
        raise SystemExit("La escaleta no salió con los 5 bloques; volvé a intentarlo.")
    escritas = []
    for k, (clave, nombre, minimo, maximo) in enumerate(BLOQUES):
        escenas = escribir_bloque(plan, k, escritas, ftxt)
        previos = set(detectar_relleno(escritas))
        n, relleno = _palabras(escenas), [p for p in detectar_relleno(escritas + escenas) if p not in previos][:3]
        if not (minimo * 0.9 <= n <= maximo * 1.1) or relleno:
            aviso = (f"ATENCIÓN: la versión anterior tenía {n} palabras" +
                     (f" y estos problemas de relleno: {'; '.join(relleno)}" if relleno else "") +
                     f". Ajustala a {minimo}-{maximo} palabras sumando hechos de la escaleta y las fuentes, no adjetivos.")
            otra = escribir_bloque(plan, k, escritas, ftxt, aviso)
            if abs(_palabras(otra) - (minimo + maximo) / 2) < abs(n - (minimo + maximo) / 2) or relleno:
                escenas = otra
        print(f"  bloque {k + 1} ({nombre}): {_palabras(escenas)} palabras, {len(escenas)} escenas")
        escritas += escenas
    ep = {k: v for k, v in plan.items() if k != "bloques"}
    ep["escenas"] = escritas
    ep["_escaleta"] = plan.get("bloques")
    return ep


# ---------------------------------------------------------------- principal
def armar(base: str, consultas: list[str], urls: list[str], extra: str = "", carpeta: str | None = None,
          por_bloques: bool = True, textos: list[str] | None = None):
    fuentes = investigar(consultas, urls, textos)
    if not fuentes:
        raise SystemExit("No encontré fuentes confiables para este caso. Probá con otro tema o mandá links.")
    ftxt = _texto_fuentes(fuentes)
    if por_bloques:
        ep = escribir_por_bloques(f"{base}\n\n{extra}", ftxt)
    else:
        ep = _pedir_guion(f"{base}\n\n{extra}\n\n{REGLAS}\n{FORMATO}\n\nFUENTES:\n{ftxt}")
    ep.setdefault("fuentes_url", [u for u, _ in fuentes])
    obs = validar(ep)
    if not por_bloques:
        ep = _ajustar_largo(ep, ftxt)
    ep = acortar_frases(ep)
    obs = validar(ep)
    obs += sorted(set(detectar_relleno(ep["escenas"])))[:5]
    ruta = guardar(ep, carpeta)
    try:
        verif = etapas.verificar(ep, os.path.dirname(ruta))
    except ia.SinServicio as e:
        verif = f"Verificación no disponible: {e}"
    return ep, obs, verif, ruta


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--oportunidad")
    ap.add_argument("--elegida", type=int, default=1)
    ap.add_argument("--tema")
    ap.add_argument("--guion")
    ap.add_argument("--revisar")
    ap.add_argument("--cambios", default="")
    ap.add_argument("--editado", help="archivo con el guion corregido por el dueño (con marcas [id])")
    ap.add_argument("--salida-md", default="aprobacion.md")
    a = ap.parse_args()
    urls = [u.rstrip(").,_*>") for u in re.findall(r"https?://\S+", (a.tema or "") + (a.cambios or "")
                                                    + (open(a.guion).read() if a.guion else ""))
            if not re.search(r"github\.com|githubusercontent|claude\.ai|anthropic\.com", u)]
    VIDEO = r"youtube\.com|youtu\.be|netflix\.com|primevideo|disneyplus|hbomax|max\.com"
    if any(re.search(VIDEO, u) for u in urls):
        print("  aviso: los links de video (YouTube, Netflix…) no se pueden leer; pegá la transcripción o tus notas "
              "en el mail después de una línea 'fuente:'")
    urls = [u for u in urls if not re.search(VIDEO, u)]

    if a.revisar and a.editado:
        actual = yaml.safe_load(open(a.revisar, encoding="utf-8"))
        ep, obs1 = aplicar_texto(actual, open(a.editado, encoding="utf-8").read())
        ep, cambios = optimizar_version(ep, os.path.dirname(a.revisar))
        ep = acortar_frases(ep)
        obs = obs1 + validar(ep) + sorted(set(detectar_relleno(ep["escenas"])))[:5]
        ruta = guardar(ep, os.path.dirname(a.revisar))
        try:
            verif = etapas.verificar(ep, os.path.dirname(ruta))
        except ia.SinServicio as e:
            verif = f"Verificación no disponible: {e}"
        open(a.salida_md, "w", encoding="utf-8").write(cambios_md(cambios) + "\n" + aprobacion_md(ep, obs, verif, ruta))
        print(ruta)
        return
    if a.revisar:
        actual = yaml.safe_load(open(a.revisar, encoding="utf-8"))
        base = ("Aplicá estos CAMBIOS que pidió el dueño del canal al guion y la pauta, sin romper las reglas. "
                f"Devolvé el JSON completo actualizado.\nCAMBIOS: {a.cambios}\n\nGUION ACTUAL:\n"
                f"{json.dumps(actual, ensure_ascii=False)}")
        ep, obs, verif, ruta = armar(base, [actual.get("titulo", "")], (actual.get("fuentes_url") or []) + urls,
                                     carpeta=os.path.dirname(a.revisar), por_bloques=False,
                                     textos=textos_pegados(a.cambios))
    elif a.guion:
        texto = open(a.guion, encoding="utf-8").read()
        base = ("El dueño del canal escribió este GUION. Respetá su texto casi literal (podés corregir errores y "
                "ajustar el largo lo mínimo para cumplir las reglas). Dividilo en escenas y armá la pauta de imágenes "
                "y agregados. Si un dato no está en las fuentes, dejalo pero anotalo en 'notas'.\n\n"
                f"GUION DEL DUEÑO:\n{texto}")
        primera = re.sub(r"\s+", " ", texto)[:200]
        base += ("\nOrganizalo en los 5 bloques de la estructura fija (gancho, contexto, primer giro, segundo giro, "
                 "desenlace y cierre), poniendo 'capitulo' en la primera escena de cada uno.")
        ep, obs, verif, ruta = armar(base, [primera[:120]], urls, por_bloques=False)
    elif a.tema:
        base = (f"Escribí un episodio sobre este TEMA propuesto por el dueño del canal: {a.tema}\n"
                "Buscá el ángulo con más tensión (contraste, pérdida, error de decisión) y una lección concreta.")
        # consultas: la primera línea del tema y, si tiene "título: caso", cada parte por separado
        linea = re.sub(r"https?://\S+", "", a.tema).strip().splitlines()[0][:120] if a.tema.strip() else a.tema
        consultas = [linea] + [p.strip() for p in linea.split(":") if len(p.strip()) > 6 and p.strip() != linea]
        ep, obs, verif, ruta = armar(base, consultas[:3], urls, textos=textos_pegados(a.tema))
    else:
        datos = json.load(open(a.oportunidad, encoding="utf-8"))
        o = datos["oportunidades"][a.elegida - 1]
        base = ("Escribí un episodio a partir de esta OPORTUNIDAD detectada en la competencia. Usá nuestra vuelta de "
                f"rosca, no copies el video de referencia.\n{json.dumps(o, ensure_ascii=False)}")
        ep, obs, verif, ruta = armar(base, o.get("consulta_wikipedia") or [o.get("titulo_propuesto", "")], urls)

    open(a.salida_md, "w", encoding="utf-8").write(aprobacion_md(ep, obs, verif, ruta))
    print(ruta)


if __name__ == "__main__":
    main()
