"""Etapas 2, 3 y 4: guion largo con tensión, pauta de imágenes + agregados y entrega para aprobación.

Entradas posibles:
  --oportunidad propuestas.json --elegida 2     una de las 3 propuestas de la Etapa 1
  --tema "texto"                                un tema o caso que propone el dueño del canal
  --guion archivo.txt                           un guion escrito por el dueño: se respeta casi literal
  --revisar episodios/x/episodio.yaml --cambios "texto"   pedido de cambios sobre un guion ya armado

Reglas fijas del canal (las del brief):
  - Español claro, directo y con ritmo; nada de tono académico ni relleno. 1.300 a 1.700 palabras (8-12 min).
  - Gancho fuerte en los primeros 30-45 s: conflicto, contradicción o pérdida concreta.
  - Bloques claros con ejemplos reales, giros y cierre seco, sin pedidos pesados.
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
- Español rioplatense neutro, claro, directo y con ritmo. Frases cortas. Nada de tono académico ni relleno vacío.
- Entre 1.300 y 1.700 palabras de narración en total (8 a 12 minutos).
- Gancho fuerte en los primeros 30 a 45 segundos (unas 80 a 110 palabras): conflicto, contradicción o pérdida
  concreta, con una cifra brutal y una pregunta que el espectador no se pueda sacar de la cabeza.
- Desarrollo por bloques claros (capítulos) con ejemplos reales, giros y una pregunta abierta cada 60-90 segundos.
- Cierre seco: la lección bajada a la vida del espectador en 2 o 3 frases, sin pedir likes ni suscripciones.
- SOLO hechos que estén en las FUENTES. Si algo es dudoso, decilo con cautela o dejalo afuera. Nunca inventes
  cifras, fechas, nombres ni citas.
- Nada de violencia explícita ni morbo: lo terrible se insinúa (apto para anunciantes). Nada de política actual.
- Números escritos con letras en la narración (la voz los lee mejor): "mil ochocientos sesenta y cuatro".
"""

FORMATO = """FORMATO DE SALIDA (JSON):
{
 "titulo": "...", "titulo_b": "título alternativo para prueba A/B",
 "miniatura": "concepto: qué se ve, máx. 3 palabras de texto, colores",
 "estilo_imagen": "cinematic still from a historical documentary film, <época y lugar>, muted desaturated colors, 35mm film grain, dramatic natural light, photorealistic, no text, no watermark, no gore",
 "personajes": {"id_corto": {"descripcion": "aspecto físico fijo en inglés: edad, pelo, barba, ropa"}},
 "fuentes": ["fuente legible 1", "..."], "fuentes_url": ["https://..."],
 "publicacion": {"gancho": "2 frases para la descripción", "hashtags": ["#a", "#b", "#c"], "etiquetas": ["..."]},
 "notas": "qué no se pudo confirmar o qué conviene revisar",
 "escenas": [
  {"id": "g_algo", "capitulo": "Nombre del capítulo (solo en la primera escena de cada bloque)",
   "voz": "1 a 4 frases de narración",
   "pauta": "qué se ve, en español, una línea",
   "imagen": {"prompt": "photorealistic shot in English: subject, action, place, light, framing"},
   "personajes": ["id_corto"],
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


def investigar(consultas: list[str], urls: list[str]) -> list[tuple[str, str]]:
    fuentes, vistos = [], set()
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
    return fuentes[:8]


def _texto_fuentes(fuentes: list) -> str:
    return "\n\n".join(f"=== FUENTE: {u}\n{t}" for u, t in fuentes)


# ---------------------------------------------------------------- validación
def validar(ep: dict) -> list[str]:
    """Corrige lo que se puede y devuelve observaciones para el dueño."""
    obs = []
    personajes = ep.get("personajes") or {}
    escenas = [e for e in ep.get("escenas", []) if e.get("voz") and (e.get("imagen") or {}).get("prompt")]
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
    if not 1300 <= palabras <= 1700:
        obs.append(f"El guion tiene {palabras} palabras (la regla pide 1.300 a 1.700).")
    gancho = 0
    for e in escenas:
        gancho += len(e["voz"].split())
        if e is not escenas[0] and e.get("capitulo"):
            break
    if not 70 <= gancho <= 130:
        obs.append(f"El gancho tiene {gancho} palabras (~{round(gancho / 2.4)} s; la regla pide 30 a 45 s).")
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
          f"{len(ep['escenas'])} escenas · ~{round(ep.get('_palabras', 0) / 12)} imágenes (una cada ~5 s)", ""]
    if obs or ep.get("notas"):
        md += ["**Para revisar:**", ""] + [f"- {o}" for o in obs] + ([f"- {ep['notas']}"] if ep.get("notas") else []) + [""]
    md += ["### Guion", ""]
    for e in ep["escenas"]:
        if e.get("capitulo"):
            md += ["", f"**[{e['capitulo'].upper()}]**", ""]
        md.append(e["voz"])
    md += ["", "### Pauta de imágenes + agregados", "", "| Escena | Imagen (movimiento) | Agregado en pantalla |",
           "|---|---|---|"]
    for e in ep["escenas"]:
        ag = " · ".join(_desc_agregado(a) for a in e.get("agregados", []) if a.get("tipo") != "marca") or "—"
        md.append(f"| {e['id']} | {e.get('pauta') or e['imagen']['prompt'][:90]} ({e.get('movimiento')}, "
                  f"{e.get('atmosfera')}) | {ag} |")
    md += ["", verificacion or "", "", f"Archivo del episodio: `{ruta_yaml}`"]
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


def guardar(ep: dict, carpeta: str | None = None) -> str:
    carpeta = carpeta or os.path.join("episodios", slug(ep.get("titulo", "episodio")))
    os.makedirs(carpeta, exist_ok=True)
    ruta = os.path.join(carpeta, "episodio.yaml")
    limpio = {k: v for k, v in ep.items() if not k.startswith("_")}
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("# Generado por Punto Límite (Etapas 2-4). Se puede editar a mano antes de aprobar.\n")
        yaml.safe_dump(limpio, f, allow_unicode=True, sort_keys=False, width=110)
    return ruta


# ---------------------------------------------------------------- principal
def armar(base: str, consultas: list[str], urls: list[str], extra: str = "", carpeta: str | None = None):
    fuentes = investigar(consultas, urls)
    if not fuentes:
        raise SystemExit("No encontré fuentes confiables para este caso. Probá con otro tema o mandá links.")
    ftxt = _texto_fuentes(fuentes)
    pedido = f"{base}\n\n{extra}\n\n{REGLAS}\n{FORMATO}\n\nFUENTES:\n{ftxt}"
    ep = _pedir_guion(pedido)
    ep.setdefault("fuentes_url", [u for u, _ in fuentes])
    obs = validar(ep)
    ep = _ajustar_largo(ep, ftxt)
    obs = validar(ep)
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
    ap.add_argument("--salida-md", default="aprobacion.md")
    a = ap.parse_args()
    urls = re.findall(r"https?://\S+", (a.tema or "") + (a.cambios or "") + (open(a.guion).read() if a.guion else ""))

    if a.revisar:
        actual = yaml.safe_load(open(a.revisar, encoding="utf-8"))
        base = ("Aplicá estos CAMBIOS que pidió el dueño del canal al guion y la pauta, sin romper las reglas. "
                f"Devolvé el JSON completo actualizado.\nCAMBIOS: {a.cambios}\n\nGUION ACTUAL:\n"
                f"{json.dumps(actual, ensure_ascii=False)}")
        ep, obs, verif, ruta = armar(base, [actual.get("titulo", "")], (actual.get("fuentes_url") or []) + urls,
                                     carpeta=os.path.dirname(a.revisar))
    elif a.guion:
        texto = open(a.guion, encoding="utf-8").read()
        base = ("El dueño del canal escribió este GUION. Respetá su texto casi literal (podés corregir errores y "
                "ajustar el largo lo mínimo para cumplir las reglas). Dividilo en escenas y armá la pauta de imágenes "
                "y agregados. Si un dato no está en las fuentes, dejalo pero anotalo en 'notas'.\n\n"
                f"GUION DEL DUEÑO:\n{texto}")
        primera = re.sub(r"\s+", " ", texto)[:200]
        ep, obs, verif, ruta = armar(base, [primera[:120]], urls)
    elif a.tema:
        base = (f"Escribí un episodio sobre este TEMA propuesto por el dueño del canal: {a.tema}\n"
                "Buscá el ángulo con más tensión (contraste, pérdida, error de decisión) y una lección concreta.")
        ep, obs, verif, ruta = armar(base, [re.sub(r"https?://\S+", "", a.tema)[:120]], urls)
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
