"""Produce un video a partir de un episodio en YAML.

Uso:
  python -m pl.producir episodios/grafton/gancho.yaml --salida salida/grafton
  (agregar --sin-red para probar sin internet: imágenes de reemplazo y voz muda)
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import yaml

from . import audio, capas, cuadros, etapas, ia, imagenes, lectura, montaje, profundidad, publicacion, voz

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ESCENA_HTML = os.path.join(RAIZ, "pl", "render", "escena.html")
LOGO = os.path.join(RAIZ, "assets", "brand", "PuntoLimite_logo.png")
# Ambiente sonoro por defecto según la atmósfera visual (cada escena puede pedir otro con "ambiente:").
ATM_AUDIO = {"lluvia": "lluvia", "niebla": "viento", "bruma": "mar", "brasas": "fuego", "fuego": "fuego",
             "interior": "interior", "mar": "mar", "tormenta": "tormenta", "ninguna": "ninguna"}
TONO_POR_ATM = {"brasas": "calido", "fuego": "calido", "interior": "calido", "niebla": "frio", "bruma": "frio",
                "mar": "frio", "lluvia": "gris", "tormenta": "noche"}
CHROME_ARGS = ["--allow-file-access-from-files", "--force-device-scale-factor=1", "--use-angle=swiftshader",
               "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]


CON_GRANDE = os.environ.get("PL_USAR_GRANDE", "1") == "1"
UMBRAL_GRANDE = int(os.environ.get("PL_UMBRAL_GRANDE", "7"))  # por debajo de este puntaje se prueba el grande
MAX_GRANDES = int(os.environ.get("PL_MAX_GRANDES", "30"))  # tope por video (~US$0,45): el gasto no se dispara
_CARAS = re.compile(r"\b(faces?|face|portrait|close[- ]?up|man|men|woman|women|boy|boys|sailors?|castaways?|captain|"
                    r"officer|crew|frenchman|person|people|figure|hands?|eyes|survivors?|cook|youth|elderly)\b", re.I)


def con_caras(e: dict) -> bool:
    """La escena muestra personas (donde el modelo grande marca más diferencia)."""
    return bool(e.get("personajes")) or bool(_CARAS.search(e["imagen"].get("prompt", "")))


def _control_caras(img: str, e: dict, personajes: dict, refs: dict) -> str | None:
    """¿Las caras de la imagen son las de los retratos de sus personajes? (solo retratos individuales)."""
    try:
        from . import caras
    except Exception:  # noqa: BLE001
        return None
    def es_grupo(datos: dict) -> bool:
        return bool(imagenes.tamano_grupo(datos)) or bool(re.search(
            r"\b(sailors|men|women|crew|group|people|soldiers|castaways|survivors|officers|workers)\b",
            datos.get("descripcion", ""), re.I))
    individuales = {p: r for p, r in (refs or {}).items() if r and not es_grupo((personajes or {}).get(p, {}))}
    esperados = [p for p in (e.get("personajes") or []) if p in individuales]
    if not esperados:
        return None
    try:
        return caras.revisar(img, esperados, individuales)
    except Exception as ex:  # noqa: BLE001
        print(f"  caras: no pude revisar {os.path.basename(img)} ({ex})")
        return None


def _solo_si_mismo_pedido(ruta: str, prompt: str) -> None:
    """Las imágenes guardadas de corridas anteriores se reusan solo si salieron del mismo pedido: un archivo con el
    mismo nombre puede ser un cuadro o la imagen de otro plan, y el control la rechazaría por eso."""
    marca = ruta + ".pedido"
    previo = open(marca, encoding="utf-8").read() if os.path.exists(marca) else None
    if os.path.exists(ruta) and previo != prompt:
        for f in (ruta, ruta + ".origen", marca, ruta + ".cuadro"):
            if os.path.exists(f):
                os.remove(f)


def _imagen_documental(toma: dict, ep: dict, destino: str, id_k: str, semilla: int, sin_red: bool,
                       usar_ia: bool, controles: dict) -> bool:
    """Toma generada (OBJETO_ENTORNO o SILUETA): un pedido corto y positivo, control visual + lector de letras,
    un segundo intento con el motivo del rechazo. Devuelve False si no pasó: el que llama pone el cuadro."""
    import shutil
    prompt = montaje.prompt_final(toma, ep)
    nota = {}
    intentos = 3 if toma.get("seguro") and toma["seguro"] != toma["prompt"] else 2
    for intento in range(intentos):
        seguro = intento == 2  # el tercero: el lugar o el objeto, sin personas
        if seguro:
            prompt = montaje.prompt_final(toma, ep, seguro=True)
        esc = {"id": id_k, "voz": toma["frase"], "personajes": [], "imagen": {"prompt": prompt},
               "chequeo": montaje.chequeo(toma, seguro, ep), "ilustracion": True,
               "debe_verse": [] if seguro else (toma.get("debe_verse") or [])}
        alt = destino if intento == 0 else destino.replace(".jpg", f"_v{intento}.jpg")
        _solo_si_mismo_pedido(alt, prompt)
        origen = imagenes.conseguir(esc, "", alt, semilla=semilla + intento * 1000, sin_red=sin_red)
        if origen in ("reemplazo", "pexels", "commons", "cuadro"):
            nota = {"ok": False, "problemas": ["el generador no devolvió imagen"]}
            continue
        with open(alt + ".pedido", "w", encoding="utf-8") as f_:
            f_.write(prompt)
        if not usar_ia or sin_red:
            nota = {"ok": True}
        else:
            nota = etapas.ojo(alt, dict(esc, contexto=etapas.contexto_visual(toma["frase"], ep)))
            leidas = lectura.palabras_visibles(alt)
            if leidas:
                nota = dict(nota, ok=False, problemas=[f"letras visibles (OCR): {' '.join(leidas[:4])}"]
                            + list(nota.get("problemas") or []))
        if nota.get("ok") is False and ep.get("_lado_libre") == "izquierda" and usar_ia and not sin_red and any(
                re.search(r"\bleft\b|izquierd", str(p_), re.I) for p_ in (nota.get("problemas") or [])):
            # lo importante quedó a la izquierda: la imagen espejada lo pone a la derecha (no lleva texto)
            from PIL import Image as _Im, ImageOps as _Ops
            _Ops.mirror(_Im.open(alt)).save(alt, quality=94)
            nota = etapas.ojo(alt, dict(esc, contexto=etapas.contexto_visual(toma["frase"], ep)))
            if lectura.palabras_visibles(alt):
                nota = dict(nota, ok=False)
            print(f"  {id_k}: espejada para dejar libre la izquierda → {'ok' if nota.get('ok') is not False else 'no'}",
                  flush=True)
        if nota.get("ok") is not False:
            if alt != destino:
                shutil.copyfile(alt, destino)
                shutil.copyfile(alt + ".origen", destino + ".origen") if os.path.exists(alt + ".origen") else None
            controles[id_k] = nota
            return True
        prompt = (montaje.prompt_final(toma, ep) + " Correction for this attempt: "
                  + "; ".join(str(p) for p in (nota.get("problemas") or [])[:2])[:300])
    controles[id_k] = dict(nota, ok=False)
    return False


def _id_de(img: str, escena_id: str) -> str:
    """Id de control de una imagen de toma (…_t3.jpg → escena_t3; la principal → escena)."""
    m = re.search(r"_(t\d+)\.jpg$", img)
    return f"{escena_id}_{m.group(1)}" if m else escena_id


def _para_ojo(e: dict, ep: dict) -> dict:
    """La escena con lo que el control tiene que exigir: ropa fija, lo que debe verse y el glosario."""
    return dict(e, vestuario=etapas.vestuario(e, ep), debe_verse=(e.get("imagen") or {}).get("debe_verse") or [],
                contexto=etapas.contexto_visual(e.get("voz", ""), ep))


def _corregida(e: dict, mejor) -> dict:
    """Reintento que aprende: el prompt suma los problemas que el control encontró en el intento anterior."""
    if not mejor or not (mejor[3].get("problemas")):
        return e
    probs = "; ".join(str(p) for p in mejor[3]["problemas"][:3])[:400]
    extra = " Previous attempt was rejected for: " + probs + ". Fix that."
    if re.search(r"spell|misspel|typo|garbl|text|writing|letter|POLL", probs, re.I):
        extra += " Show no readable writing at all."
    im = dict(e["imagen"], prompt=e["imagen"].get("prompt", "") + extra)
    return dict(e, imagen=im)


def _imagen_con_control(e: dict, ep: dict, img: str, sin_red: bool, usar_ia: bool, personajes: dict, refs: dict,
                        semilla: int, controles: dict) -> str:
    """Genera la imagen; con IA, mejora el prompt y la revisa. Si el control la rechaza, prueba otra variante."""
    estilo = ep.get("estilo_imagen", "")
    if usar_ia and not sin_red and e["imagen"].get("prompt"):
        e = dict(e, imagen=dict(e["imagen"], prompt=etapas.mejorar_prompt(e, ep, os.path.dirname(img))))
    origen = imagenes.conseguir(e, estilo, img, semilla=semilla, sin_red=sin_red, personajes=personajes, refs=refs)
    if not usar_ia or sin_red or origen in ("reemplazo", "pexels", "commons"):
        return origen
    mejor = None
    for variante in range(3):  # hasta dos reintentos si el control la rechaza (cantidad, chicos, collage...)
        if variante:
            alt = img.replace(".jpg", f"_v{variante}.jpg")
            o = imagenes.conseguir(_corregida(e, mejor), estilo, alt, semilla=semilla, sin_red=sin_red,
                                   personajes=personajes, refs=refs, variante=variante)
            if o == "reemplazo":
                break
        else:
            alt, o = img, origen
        nota = etapas.ojo(alt, _para_ojo(e, ep))
        if origen not in ("foto del dueño", "commons"):
            leidas = lectura.palabras_visibles(alt)
            if leidas:
                nota = dict(nota, ok=False, problemas=[f"letras visibles (OCR): {' '.join(leidas[:4])}"]
                            + list(nota.get("problemas") or []))
        cara = _control_caras(alt, e, personajes, refs)
        if cara:  # misma persona de principio a fin: si la cara no es la del retrato, se hace otra
            nota = dict(nota, ok=False, problemas=(nota.get("problemas") or []) + [cara])
            print(f"  {e['id']}: {cara}", flush=True)
        puntaje = nota.get("puntaje") or (10 if nota.get("ok") else 0)
        if cara:
            puntaje = min(puntaje, 4)
        if mejor is None or puntaje > mejor[0]:
            mejor = (puntaje, alt, o, nota)
        if nota.get("ok") is not False:  # un buen puntaje no salva una imagen que rompe una regla
            break
    puntaje, alt, o, nota = mejor
    # Caras: si el modelo chico salió flojo en una escena con personas, se prueba UNA vez el modelo grande
    # y se queda el grande solo si el control lo puntúa claramente mejor (diferencia de 2 puntos o más).
    # si después de los reintentos sigue rompiendo una regla, se prueba una vez el modelo grande con las correcciones
    falla = nota.get("ok") is False
    if CON_GRANDE and (falla or (con_caras(e) and puntaje < UMBRAL_GRANDE)) \
            and imagenes.GASTO.get("grandes", 0) < MAX_GRANDES:
        g = img.replace(".jpg", "_g.jpg")
        og = imagenes.conseguir(_corregida(e, mejor) if falla else e, estilo, g, semilla=semilla, sin_red=sin_red,
                                personajes=personajes, refs=refs, grande=True)
        if og != "reemplazo" and os.path.exists(g):
            nota_g = etapas.ojo(g, _para_ojo(e, ep))
            pg = nota_g.get("puntaje") or (10 if nota_g.get("ok") else 0)
            print(f"  {e['id']}: chico {puntaje}/10, grande {pg}/10", flush=True)
            if pg >= puntaje + 2 or (falla and nota_g.get("ok") is not False):
                if alt != img:
                    os.remove(alt)
                    if os.path.exists(alt + ".origen"):
                        os.remove(alt + ".origen")
                alt, o, nota = g, og, dict(nota_g, modelo="grande")
            else:
                os.remove(g)
                if os.path.exists(g + ".origen"):
                    os.remove(g + ".origen")
    if alt != img:
        os.replace(alt, img)
        os.replace(alt + ".origen", img + ".origen")
    for sobra in (img.replace(".jpg", "_v1.jpg"), img.replace(".jpg", "_v2.jpg"), img.replace(".jpg", "_g.jpg")):
        for f in (sobra, sobra + ".origen"):
            if os.path.exists(f):
                os.remove(f)
    controles[e["id"]] = nota
    return o


DURACION_TOMA = float(os.environ.get("PL_DURACION_TOMA", "5"))
MOVIMIENTOS = ["zoom_in", "pan_derecha", "zoom_out", "pan_izquierda", "grua", "orbita"]


def cortes_de_tomas(texto: str, palabras: list, duracion: float, objetivo: float = DURACION_TOMA) -> list:
    """Divide la narración de una escena en tomas de ~`objetivo` segundos.

    Corta en el inicio de una palabra, preferentemente después de un punto o una coma, para que
    la imagen cambie cuando la voz respira. Devuelve [(inicio, frase)] con tiempos relativos a la voz.
    """
    n = max(1, round(duracion / objetivo))
    if n == 1 or not palabras:
        return [(0.0, texto)]
    escritas = texto.split()
    tiempos = [p[1] for p in palabras]
    if len(escritas) != len(tiempos):  # edge-tts a veces junta o separa palabras: repartimos proporcionalmente
        tiempos = [duracion * i / len(escritas) for i in range(len(escritas))]
    cortes = [0]
    for k in range(1, n):
        meta = duracion * k / n
        candidatos = [i for i in range(cortes[-1] + 2, len(escritas) - 1) if abs(tiempos[i] - meta) < 1.6]
        if not candidatos:
            continue
        pausa = [i for i in candidatos if escritas[i - 1][-1] in ".,;:?!"]
        mejor = min(pausa or candidatos, key=lambda i: abs(tiempos[i] - meta))
        cortes.append(mejor)
    cortes.append(len(escritas))
    return [(tiempos[a], " ".join(escritas[a:b])) for a, b in zip(cortes, cortes[1:])]


def rehacer_imagenes(ep: dict, dir_sal: str) -> None:
    """`rehacer:` del episodio (lista de escenas o personajes): borra una sola vez sus imágenes guardadas
    (principal, tomas, fondos y máscaras) para que se generen de nuevo."""
    import glob
    import hashlib
    pedido = ep.get("rehacer") or []
    if not pedido:
        return
    # `rehacer_vez:` permite repetir la misma lista otra vez (cada número nuevo rehace de nuevo)
    clave = repr(sorted(map(str, pedido))) + str(ep.get("rehacer_vez") or "")
    marca = os.path.join(dir_sal, "rehecho_" + hashlib.md5(clave.encode()).hexdigest()[:8] + ".png")
    if os.path.exists(marca):
        return
    ids = {e["id"] for e in ep["escenas"] if e["id"] in pedido or set(e.get("personajes") or []) & set(pedido)}
    borradas = 0
    for i, e in enumerate(ep["escenas"]):
        if e["id"] not in ids:
            continue
        for f in glob.glob(os.path.join(dir_sal, f"{i:02d}_{e['id']}.*")) + \
                glob.glob(os.path.join(dir_sal, f"{i:02d}_{e['id']}_[bt]*")) + \
                glob.glob(os.path.join(dir_sal, f"{i:02d}_{e['id']}_fondo*")) + \
                glob.glob(os.path.join(dir_sal, f"{i:02d}_{e['id']}_mask*")) + \
                glob.glob(os.path.join(dir_sal, f"{i:02d}_{e['id']}_prof*")) + \
                glob.glob(os.path.join(dir_sal, f"{i:02d}_{e['id']}_capas*")):
            if "_voz" not in f:
                os.remove(f)
                borradas += 1
    from PIL import Image
    Image.new("RGB", (1, 1)).save(marca)  # .png: queda en la caché junto con las imágenes
    print(f"  rehacer: {len(ids)} escenas, {borradas} archivos borrados para generarlos de nuevo")


def foto_propia(ep: dict, escena_id: str) -> str | None:
    """fotos/<id de la escena>.jpg (o .png/.jpeg/.webp) junto al episodio: la foto que mandó el dueño."""
    carpeta = os.path.join(ep.get("_carpeta", ""), "fotos")
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        f = os.path.join(carpeta, escena_id + ext)
        if os.path.exists(f):
            return f
    return None


def armar_linea_de_tiempo(ep: dict, dir_sal: str, sin_red: bool, voz_nombre: str, usar_ia: bool = False) -> dict:
    escenas, voces, ambientes, golpes, roces, tics, origenes, frases = [], [], [], [], [], [], {}, []
    bloques = []  # inicio de cada bloque (capítulo): transición sonora corta
    controles = {}
    musicas, clima = [], "ninguna"
    estilo = ep.get("estilo_imagen", "")
    personajes = ep.get("personajes") or {}
    refs = {}
    rehacer_imagenes(ep, dir_sal)
    # reglas fijas de imagen (manos, ropa de los personajes, textos, disfraces): se corrigen solas antes de generar
    glos = etapas.glosario_visual(ep, dir_sal, usar_ia and not sin_red)
    print(f"  glosario visual: {len(glos)} términos ({', '.join(list(glos)[:8])})", flush=True)
    saneados = etapas.sanear_prompts(ep, dir_sal, usar_ia and not sin_red)
    for c in saneados:
        print("  prompt corregido:", c, flush=True)
    # montaje documental: no se generan caras de personas reales (sin retratos de referencia)
    for lugar, datos in (ep.get("lugares") or {}).items():  # fotos reales de lugares: referencia fija
        f = os.path.join(ep.get("_carpeta", ""), (datos or {}).get("foto", ""))
        refs[f"lugar:{lugar}"] = f if (datos or {}).get("foto") and os.path.exists(f) else None
        print(f"  lugar {lugar}: {'foto de referencia' if refs[f'lugar:{lugar}'] else 'sin foto'}")
    # la narración se hace antes, por bloque (Gemini) o escena por escena (respaldo); nunca se mezclan voces
    destinos = [os.path.join(dir_sal, f"{i:02d}_{e['id']}_voz") for i, e in enumerate(ep["escenas"])]
    voz_nombre = voz.narrar_episodio(ep, destinos, voz_nombre, sin_red)
    print(f"  voz: {voz_nombre}")
    t = 0.6
    for i, e in enumerate(ep["escenas"]):
        print(f"[{i + 1}/{len(ep['escenas'])}] {e['id']}")
        # ---- montaje documental (REGLAS_DE_MONTAJE.md): una toma por frase, tipo decidido antes de generar
        propia = foto_propia(ep, e["id"])
        n = voz.narrar(e["voz"], os.path.join(dir_sal, f"{i:02d}_{e['id']}_voz"), voz=voz_nombre, sin_red=sin_red)
        ini = t
        t_voz = ini + 0.25
        fin = t_voz + n["duracion"] + 0.55
        if i == len(ep["escenas"]) - 1:
            fin += 2.2
        objetivo = 4.0 if ini < 45 else 6.0  # gancho con cortes rápidos; después, ~6 s por toma
        segmentos = cortes_de_tomas(e["voz"], n["palabras"], n["duracion"], objetivo)
        plan = montaje.planificar_escena(e, ep, [f for _, f in segmentos], dir_sal, usar_ia and not sin_red,
                                         bool(propia))
        print("  montaje: " + " · ".join(p_["tipo"] for p_ in plan), flush=True)
        tomas, carteles = [], []
        img2 = prof2 = fondo = masc = None
        for k, ((t_rel, frase), toma) in enumerate(zip(segmentos, plan)):
            id_k = e["id"] if k == 0 else f"{e['id']}_t{k}"
            img_k = os.path.join(dir_sal, f"{i:02d}_{e['id']}_s{k}.jpg")
            plano = toma["tipo"]
            if plano == "ARCHIVO":
                imagenes.ajustar_foto(propia, img_k)
                with open(img_k + ".origen", "w") as f_:
                    f_.write("propia")
                origenes[id_k] = "propia"
            elif plano in montaje.GENERADAS and _imagen_documental(toma, ep, img_k, id_k, i * 10 + k,
                                                                             sin_red, usar_ia, controles):
                origenes[id_k] = open(img_k + ".origen").read().strip() if os.path.exists(img_k + ".origen") else "ia"
            else:
                if plano != "MAPA_DATO":  # la imagen no pasó el control: va su cuadro de respaldo
                    controles[id_k] = dict(controles.get(id_k) or {}, reemplazada=True)
                    motivo = "; ".join(str(x) for x in ((controles.get(id_k) or {}).get("problemas") or [])[:2])
                    print(f"  {id_k}: no pasó el control ni con el pedido seguro; va un cuadro ({motivo[:160]})",
                          flush=True)
                    plano = "MAPA_DATO"
                cuadros.dibujar(toma["cuadro"], img_k,
                                dir_sal, sin_red)
                origenes[id_k] = "cuadro"
            prof_k = (profundidad.mapa(img_k, img_k.replace(".jpg", "_prof.png"))
                      if plano != "MAPA_DATO" and e.get("profundidad", True) else None)
            previo = tomas[-1]["mov"] if tomas else (escenas[-1]["tomas"][-1]["mov"] if escenas else None)
            mov = MOVIMIENTOS[(i + k) % len(MOVIMIENTOS)]
            if mov == previo:
                mov = MOVIMIENTOS[(MOVIMIENTOS.index(mov) + 1) % len(MOVIMIENTOS)]
            tomas.append({"ini": ini if k == 0 else t_voz + t_rel - 0.25, "img": img_k, "prof": prof_k,
                          "fondo": None, "mascara": None, "mov": mov, "frase": frase, "id": id_k,
                          "texto": toma.get("texto"), "tipo": plano})
            if toma.get("texto"):  # apodos o nombres de carteles: los escribe el sistema, bien escritos
                carteles.append({"tipo": "cartel", "texto": toma["texto"].upper(), "t": t_voz + t_rel - 0.1,
                                 "hasta": None, "k": len(tomas) - 1})
            if toma.get("rotulo") and plano != "MAPA_DATO":  # fecha, lugar, nombre o cifra sobre la imagen
                carteles.append({"tipo": "rotulo", "texto": toma["rotulo"].upper(), "t": t_voz + t_rel + 0.3,
                                 "hasta": None, "k": len(tomas) - 1})
        img, prof = tomas[0]["img"], tomas[0]["prof"]
        origenes[e["id"]] = origenes.get(e["id"], "cuadro")
        for a_, b_ in zip(tomas, tomas[1:] + [{"ini": fin}]):
            a_["fin"] = b_["ini"]
        for c in carteles:  # cada cartel dura lo que su toma
            c["hasta"] = tomas[c.pop("k")]["fin"] - 0.2
        voces.append((n["wav"], t_voz))
        frases.append({"t": t_voz, "dur": n["duracion"], "texto": e["voz"], "palabras": n["palabras"],
                       "capitulo": e.get("capitulo"), "ini": ini})

        def momento(clave, defecto=0.0):
            w = voz.cuando_dice(n["palabras"], clave) if clave else None
            return t_voz + (w if w is not None else defecto) - 0.05

        ags = list(carteles)
        for a in e.get("agregados", []):
            a = dict(a)
            if a.get("al_fin"):
                a["t"] = t_voz + n["duracion"] + 0.3
            elif isinstance(a.get("al_decir"), list):
                a["ts"] = [momento(k, j * 0.8) for j, k in enumerate(a["al_decir"])]
                a["t"] = a["ts"][0]
            else:
                a["t"] = momento(a.get("al_decir"))
            if a["tipo"] == "contador" and a["de"] != a["a"]:
                pasos = abs(a["de"] - a["a"])
                tics += [a["t"] + 0.35 + 1.3 * k / pasos for k in range(1, pasos + 1)]
            # sobre un cuadro de datos no va otro texto encima (el cuadro ya lo dice)
            en = next((tm for tm in tomas if tm["ini"] <= a.get("t", 0) < tm.get("fin", 1e9)), None)
            if en and en.get("tipo") == "MAPA_DATO" and a["tipo"] not in ("marca", "titulo"):
                continue
            ags.append(a)

        # la escena no se corta hasta que termine de animarse su último agregado
        if ags:
            ultimo = max(max(a.get("ts") or [a["t"]]) for a in ags if not a.get("al_fin"))  if any(
                not a.get("al_fin") for a in ags) else ini
            extra = 2.0 if any(a["tipo"] in ("contador", "linea_tiempo", "mapa", "cita") for a in ags) else 1.2
            fin = max(fin, ultimo + extra)
        atm = e.get("atmosfera", "ninguna")
        sonidos = e.get("sonido") or []
        ambientes.append((e.get("ambiente") or ("tormenta" if "tormenta" in sonidos else ATM_AUDIO.get(atm, "ninguna")),
                          ini, fin))
        clima = e.get("musica", clima)  # la música sigue igual hasta que una escena pida otro clima
        musicas.append((clima, ini, fin))
        for s in sonidos:
            if s.startswith("golpe@"):
                golpes.append(momento(s.split("@", 1)[1]))
        if i > 0:
            roces.append(ini)
            if e.get("capitulo"):
                bloques.append(ini)

        url = (lambda r: "file://" + os.path.abspath(r) if r else None)
        escenas.append({"id": e["id"], "ini": ini, "fin": fin, "mov": e.get("movimiento", "zoom_in"),
                        "atm": atm, "img": url(img), "prof": url(prof), "img2": url(img2), "prof2": url(prof2),
                        "fondo": url(fondo), "mascara": url(masc),
                        "tono": e.get("tono", TONO_POR_ATM.get(atm, "neutro")), "intensidad": e.get("intensidad", 1),
                        "foco": e.get("foco", 0.35), "sacudida": e.get("sacudida", False),
                        "saturacion": e.get("saturacion", 0.72), "agregados": ags,
                        "tomas": [dict(tm, img=url(tm["img"]), prof=url(tm["prof"]), fondo=url(tm.get("fondo")),
                                       mascara=url(tm.get("mascara"))) for tm in tomas]})
        escenas[-1]["tomas"][-1]["fin"] = fin
        t = fin
    dur = t + 0.4
    return {"duracion": dur, "escenas": escenas, "logo": "file://" + LOGO,
            "_audio": {"voces": voces, "ambientes": ambientes, "golpes": golpes, "roces": roces, "tics": tics,
                       "musicas": musicas, "bloques": bloques},
            "_origenes": origenes, "_frases": frases, "_controles": controles, "_saneados": saneados}


def _filmar_tramo(args) -> str:
    """Filma los cuadros [desde, hasta) en un navegador propio. Corre en un proceso aparte."""
    tl_js, desde, hasta, fps, destino = args
    from playwright.sync_api import sync_playwright
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps),
                           "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                           # tope de 10 Mbps: lo que YouTube recomienda para 1080p (la lluvia y el grano inflaban
                           # el archivo a 25 Mbps sin ganar calidad visible después de que YouTube lo recomprime)
                           "-maxrate", "10M", "-bufsize", "20M",
                           "-pix_fmt", "yuv420p", "-r", str(fps), destino], stdin=subprocess.PIPE)
    with sync_playwright() as p:
        nav = p.chromium.launch(executable_path=os.environ.get("PL_CHROME") or None,
                                args=CHROME_ARGS)
        pag = nav.new_page(viewport={"width": 1920, "height": 1080})
        pag.add_init_script("window.TL = " + json.dumps(tl_js) + ";")
        pag.goto("file://" + ESCENA_HTML)
        pag.wait_for_function("window.listo === true")
        pag.evaluate("Promise.all([...document.images].map(i => i.decode().catch(() => 0)))")
        pag.wait_for_timeout(500)
        t0 = time.time()
        for i in range(desde, hasta):
            pag.evaluate(f"render({i / fps})")
            ff.stdin.write(pag.screenshot(type="jpeg", quality=92))
            if (i - desde) % 300 == 0:
                print(f"  tramo {desde}: cuadro {i - desde}/{hasta - desde} ({time.time() - t0:.0f}s)", flush=True)
        nav.close()
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError(f"ffmpeg falló en el tramo {desde}")
    return destino


def _unir_mp4(archivos: list, destino: str) -> None:
    lista = destino + ".txt"
    with open(lista, "w") as f:
        f.writelines(f"file '{os.path.abspath(a)}'\n" for a in archivos)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lista,
                    "-c", "copy", destino], check=True)
    os.remove(lista)


def filmar_rango(tl_js: dict, desde: int, hasta: int, fps: int, salida_mp4: str, procesos: int | None = None) -> None:
    """Filma los cuadros [desde, hasta) repartidos en procesos (uno por núcleo) y los une sin recodificar."""
    total = hasta - desde
    procesos = max(1, min(procesos or os.cpu_count() or 1, 8, total // fps or 1))
    cortes = [desde + round(total * k / procesos) for k in range(procesos + 1)]
    base = salida_mp4.replace(".mp4", "")
    tramos = [(tl_js, cortes[k], cortes[k + 1], fps, f"{base}_p{k:02d}.mp4") for k in range(procesos)]
    print(f"  filmando cuadros {desde}-{hasta} ({total}) en {procesos} procesos")
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=procesos) as ex:
        archivos = list(ex.map(_filmar_tramo, tramos))
    _unir_mp4(archivos, salida_mp4)
    for a in archivos:
        os.remove(a)
    print(f"  filmación lista en {time.time() - t0:.0f}s")


def filmar(tl: dict, salida_mp4: str, fps: int = 30, procesos: int | None = None) -> None:
    tl_js = {k: v for k, v in tl.items() if not k.startswith("_")}
    filmar_rango(tl_js, 0, int(tl["duracion"] * fps), fps, salida_mp4, procesos)


def montar(dir_sal: str, muda: str) -> str:
    """Video final: imagen + mezcla de sonido normalizada para YouTube (-14 LUFS)."""
    final = os.path.join(dir_sal, "video.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", muda, "-i", os.path.join(dir_sal, "mezcla.wav"),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", final], check=True)
    return final


def cuadros_de_control(tl: dict, dir_sal: str, momentos: list) -> None:
    from playwright.sync_api import sync_playwright
    tl_js = {k: v for k, v in tl.items() if not k.startswith("_")}
    with sync_playwright() as p:
        nav = p.chromium.launch(executable_path=os.environ.get("PL_CHROME") or None, args=CHROME_ARGS)
        pag = nav.new_page(viewport={"width": 1920, "height": 1080})
        pag.add_init_script("window.TL = " + json.dumps(tl_js) + ";")
        pag.goto("file://" + ESCENA_HTML)
        pag.wait_for_function("window.listo === true")
        pag.wait_for_timeout(800)
        for m in momentos:
            pag.evaluate(f"render({m})")
            pag.screenshot(path=os.path.join(dir_sal, f"control_{m:05.1f}.jpg"), type="jpeg", quality=85)
        nav.close()


def muestras_de_voz(ep: dict, dir_sal: str) -> None:
    texto = " ".join(e["voz"] for e in ep["escenas"])
    os.makedirs(os.path.join(dir_sal, "voces"), exist_ok=True)
    for v in voz.VOCES_MUESTRA:
        try:
            voz.narrar(texto, os.path.join(dir_sal, "voces", v))
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", os.path.join(dir_sal, "voces", v + ".wav"),
                            "-b:a", "128k", os.path.join(dir_sal, f"voz_{v}.mp3")], check=True)
        except Exception as e:  # noqa: BLE001
            print(f"  muestra {v} falló: {e}")


def guion_grafico(tl: dict, dir_sal: str, por_hoja: int = 24) -> None:
    """Hojas con cada imagen del video y la frase que se escucha: se revisa todo en dos minutos sin ver el video.
    Marca en rojo lo que no pasó el control y en naranja lo reemplazado por otra imagen de la escena."""
    from PIL import Image, ImageDraw, ImageFont
    ruta = lambda r: (r or "").replace("file://", "", 1)  # en la línea de tiempo las imágenes van como file://
    fichas = [dict(t, img=ruta(t.get("img"))) for e in tl.get("escenas", []) for t in e.get("tomas", [])
              if t.get("img") and os.path.exists(ruta(t.get("img")))]
    if not fichas:
        return
    ctl = tl.get("_controles") or {}
    try:
        f_txt = ImageFont.truetype("DejaVuSans.ttf", 15)
        f_id = ImageFont.truetype("DejaVuSans-Bold.ttf", 14)
    except OSError:
        f_txt = f_id = ImageFont.load_default()
    W, H, TX, COL = 400, 225, 84, 4
    for h in range(0, len(fichas), por_hoja):
        lote = fichas[h:h + por_hoja]
        filas = (len(lote) + COL - 1) // COL
        hoja = Image.new("RGB", (COL * (W + 12) + 12, filas * (H + TX + 12) + 12), (18, 18, 20))
        d = ImageDraw.Draw(hoja)
        for j, t in enumerate(lote):
            x, y = 12 + (j % COL) * (W + 12), 12 + (j // COL) * (H + TX + 12)
            im = Image.open(t["img"]).convert("RGB")
            im.thumbnail((W, H))
            hoja.paste(im, (x, y))
            c = ctl.get(t.get("id")) or {}
            color = (230, 160, 40) if c.get("reemplazada") else (220, 60, 50) if c.get("ok") is False else None
            if color:
                d.rectangle([x - 3, y - 3, x + W + 2, y + H + 2], outline=color, width=4)
            d.text((x, y + H + 4), f"{t.get('id', '')}  ·  {t.get('tipo', '')}" + (f"  ·  cartel: {t['texto']}" if t.get("texto") else ""),
                   font=f_id, fill=(235, 225, 205))
            frase, lineas = (t.get("frase") or "").split(), [""]
            for w in frase:
                if d.textlength(lineas[-1] + " " + w, font=f_txt) > W:
                    if len(lineas) == 3:
                        lineas[-1] += "…"
                        break
                    lineas.append(w)
                else:
                    lineas[-1] = (lineas[-1] + " " + w).strip()
            d.multiline_text((x, y + H + 24), "\n".join(lineas), font=f_txt, fill=(200, 200, 200), spacing=3)
        hoja.save(os.path.join(dir_sal, f"guion_grafico_{h // por_hoja + 1}.jpg"), quality=82)


def control_final(tl: dict, wav: str, dir_sal: str) -> None:
    """Resumen corto y honesto para el aviso de revisión: lo que el sistema controló solo y lo que quedó mal."""
    import json
    lineas = ["### Control automático"]
    try:
        s = json.load(open(wav + ".control.json"))
    except (OSError, ValueError):
        s = None
    if s:
        if s["escenas_mudas"]:
            lineas.append(f"- ❌ Voz: {len(s['escenas_mudas'])} escenas sin narración ({', '.join(s['escenas_mudas'][:6])})")
        else:
            lineas.append(f"- ✅ Voz: las {s['escenas_con_voz']} escenas tienen narración")
        lineas.append(("- ✅ " if s["musica"] else "- ❌ ") + ("Música presente" if s["musica"] else "Sin música"))
        if s.get("fondo_bajo_voz_db") is not None:
            ok = 14 <= s["fondo_bajo_voz_db"] <= 20
            lineas.append(f"- {'✅' if ok else '⚠️'} Fondo {s['fondo_bajo_voz_db']} dB bajo la voz (meta 14 a 20)")
    malas = {k: v for k, v in (tl.get("_controles") or {}).items() if v.get("ok") is False}
    total = len(tl.get("_controles") or {})
    if total:
        lineas.append(f"- {'✅' if not malas else '⚠️'} Imágenes: {total - len(malas)} de {total} pasaron el control visual")
        for k, v in list(malas.items())[:8]:
            lineas.append(f"  - `{k}`: {'; '.join((v.get('problemas') or [])[:2])}")
    tipos = [tm.get("tipo") for e in tl.get("escenas", []) for tm in e.get("tomas", []) if tm.get("tipo")]
    if tipos:
        datos = sum(x == "MAPA_DATO" for x in tipos) / len(tipos)
        lineas.append(f"- {'✅' if datos <= .15 else '⚠️'} Montaje: {round((1 - datos) * 100)}% imágenes que cuentan "
                      f"la historia, {round(datos * 100)}% pantallas de datos (meta ≤ 15 %); "
                      f"{sum(x == 'ESCENA' for x in tipos)} escenas, {sum(x == 'OBJETO_ENTORNO' for x in tipos)} "
                      f"lugares u objetos, {sum(x == 'ARCHIVO' for x in tipos)} fotos reales")
    if tl.get("_saneados"):
        lineas.append(f"- 🔧 Prompts corregidos solos antes de generar: {len(tl['_saneados'])}")
    with open(os.path.join(dir_sal, "control_final.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("episodio")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--sin-red", action="store_true")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--voz", default=os.environ.get("PL_VOZ", voz.VOZ_POR_DEFECTO))
    ap.add_argument("--solo-control", action="store_true", help="solo cuadros de muestra, sin video")
    ap.add_argument("--muestras", action="store_true", help="también exportar la narración con varias voces")
    ap.add_argument("--procesos", type=int, default=None, help="procesos de filmación en paralelo")
    ap.add_argument("--ia", action="store_true",
                    help="usar las etapas de calidad con IA: verificación, revisión, prompts, control visual y de voz")
    ap.add_argument("--exigir-ia", action="store_true",
                    help="cortar si alguna escena quedó con imagen de reemplazo (evita publicar un video roto)")
    ap.add_argument("--fase", choices=["todo", "preparar", "tramo", "unir"], default="todo",
                    help="preparar: imágenes, sonido y línea de tiempo · tramo: filmar una parte · unir: video final")
    ap.add_argument("--tramo", type=int, default=0)
    ap.add_argument("--tramos", type=int, default=1)
    a = ap.parse_args()

    if a.fase == "tramo":  # una de varias máquinas: filma solo su parte del video
        tl_js = json.load(open(os.path.join(a.salida, "linea.json"), encoding="utf-8"))
        total = int(tl_js["duracion"] * a.fps)
        desde, hasta = total * a.tramo // a.tramos, total * (a.tramo + 1) // a.tramos
        filmar_rango(tl_js, desde, hasta, a.fps, os.path.join(a.salida, f"tramo_{a.tramo:02d}.mp4"), a.procesos)
        return
    if a.fase == "unir":
        import glob
        partes = sorted(glob.glob(os.path.join(a.salida, "tramo_*.mp4")))
        muda = os.path.join(a.salida, "imagen.mp4")
        _unir_mp4(partes, muda)
        print("Listo:", montar(a.salida, muda), f"({len(partes)} tramos)")
        return

    ep = yaml.safe_load(open(a.episodio, encoding="utf-8"))
    ep["_carpeta"] = os.path.dirname(a.episodio)
    from .guionista import marcar_protagonistas
    for aviso in marcar_protagonistas(ep):  # regla: protagonistas marcados en toda escena que los nombra
        print("  " + aviso)
    os.makedirs(a.salida, exist_ok=True)
    informe = []
    if a.ia and not a.sin_red:
        for nombre, etapa in [("verificación", etapas.verificar), ("revisión", etapas.revisar),
                              ("empaque", etapas.empaque)]:
            try:
                informe.append(etapa(ep, a.salida))
                print(f"  {nombre}: lista")
            except ia.SinServicio as e:
                informe.append(f"## {nombre.capitalize()}\n\nNo se pudo hacer: {e}\n")
    # coherencia visual (cantidades, época, elenco, contrastes) si el episodio no pasó por la revisión de pauta
    if a.ia and not a.sin_red and not any(e.get("chequeo") for e in ep["escenas"]):
        for o in etapas.coherencia_pauta(ep, a.salida):
            print("  " + o)
    if "only adult men" in etapas.elenco(ep):
        for e in ep["escenas"]:
            e["solo_hombres"] = True
    for e in ep["escenas"]:
        e["epoca"] = etapas._epoca(ep)
    if not etapas.hay_chicos(ep):
        for e in ep["escenas"]:
            e["sin_chicos"] = True
        for datos in (ep.get("personajes") or {}).values():  # "youth", "boy": en un relato sin chicos son adultos
            datos["descripcion"] = etapas.adultos(datos.get("descripcion", ""))
    try:
        tl = armar_linea_de_tiempo(ep, a.salida, a.sin_red, a.voz, usar_ia=a.ia)
    except imagenes.CupoAgotado:
        import glob
        hechas = len([f for f in glob.glob(os.path.join(a.salida, "*.jpg.origen"))
                      if open(f).read().strip() not in ("reemplazo", "")])
        with open(os.path.join(a.salida, "ESPERANDO_CUPO"), "w", encoding="utf-8") as f:
            f.write(f"{hechas}\n")
        print(f"PAUSA: se agotó la cuota gratis de imágenes del día. Hay {hechas} imágenes listas y guardadas; "
              "la producción sigue sola mañana después de las 21:00 (hora argentina).")
        sys.exit(75)
    json.dump({k: v for k, v in tl.items() if not k.startswith("_")}, open(os.path.join(a.salida, "linea.json"), "w"),
              ensure_ascii=False, indent=1)
    publicacion.informe_imagenes(tl["_origenes"], imagenes.ULTIMO_ERROR, a.salida)
    # control de la voz: escenas donde la narración tiene huecos o le faltan frases (va en el mail)
    import glob
    problemas_voz = []
    for j in sorted(glob.glob(os.path.join(a.salida, "*_voz.json"))):
        try:
            p_ = json.load(open(j)).get("problema")
        except Exception:  # noqa: BLE001
            p_ = None
        if p_:
            problemas_voz.append(f"- `{os.path.basename(j)[:-9]}`: {p_}")
    with open(os.path.join(a.salida, "imagenes.md"), "a", encoding="utf-8") as f:
        f.write("\n\n" + ("⚠️ **Voz con problemas (revisar antes de publicar):**\n" + "\n".join(problemas_voz)
                          if problemas_voz else "✅ La voz se escucha completa en todas las escenas.") + "\n")
    if problemas_voz:
        print("  ⚠️ voz con problemas:\n" + "\n".join(problemas_voz))
    n = imagenes.GASTO['neuronas']
    print(f"  imágenes nuevas: {imagenes.GASTO['imagenes']} ({imagenes.GASTO.get('grandes', 0)} con el modelo grande, "
          f"{imagenes.GASTO.get('capas', 0)} fondos limpios para capas) · "
          f"~{n} neuronas · costo extra estimado US${max(0, n - 10000) * 0.011 / 1000:.2f}")
    malas = [k for k, v in tl["_origenes"].items() if v == "reemplazo"]
    if a.exigir_ia and malas:
        sys.exit(f"ERROR: {len(malas)} escenas sin imagen real ({', '.join(malas)}). "
                 "Si es cupo diario agotado, volvé a correr mañana: las imágenes ya hechas quedan guardadas y "
                 "el sistema sigue desde ahí. Si no, revisá CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN. "
                 "Detalle en salida/imagenes.md")
    publicacion.subtitulos(tl["_frases"], os.path.join(a.salida, "subtitulos.srt"))
    import glob
    creditos = [open(c, encoding="utf-8").read().strip() for c in sorted(glob.glob(os.path.join(a.salida, "*.credito")))]
    publicacion.ficha_youtube(ep, tl["_frases"], tl["duracion"], os.path.join(a.salida, "publicacion.md"), creditos)
    momentos = [round(e["fin"] - 0.45, 2) for e in tl["escenas"]]  # final de cada escena: todos los agregados ya visibles
    cuadros_de_control(tl, a.salida, momentos)
    if a.solo_control:
        return
    au = tl["_audio"]
    wav = os.path.join(a.salida, "mezcla.wav")
    audio.mezclar(tl["duracion"], au["voces"], au["ambientes"], au["golpes"], au["roces"], au["tics"], wav,
                  au["musicas"], au.get("bloques"))
    control_final(tl, wav, a.salida)
    guion_grafico(tl, a.salida)
    muda = os.path.join(a.salida, "imagen.mp4")
    if a.ia and not a.sin_red:
        mp3 = os.path.join(a.salida, "control_voz.mp3")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-ac", "1", "-ar", "16000", "-b:a", "48k",
                        mp3], check=True)
        informe.append(etapas.oido(mp3, ep))
    if tl["_controles"]:
        informe.append("## Control visual\n\n| Escena | Puntaje | Observaciones |\n|---|---|---|\n" + "\n".join(
            f"| {k} | {v.get('puntaje', '')} | {'; '.join(v.get('problemas') or []) or 'ok'} |"
            for k, v in tl["_controles"].items()))
    if informe:
        informe.append("## Qué servicio hizo cada tarea\n\n" + ia.informe_uso())
        with open(os.path.join(a.salida, "informe_ia.md"), "w", encoding="utf-8") as f:
            f.write("\n\n".join(x for x in informe if x))
    if a.muestras and not a.sin_red:
        muestras_de_voz(ep, a.salida)
    if a.fase == "preparar":
        print(f"Preparado: {tl['duracion']:.1f} s, {int(tl['duracion'] * a.fps)} cuadros para filmar")
        return
    filmar(tl, muda, a.fps, a.procesos)
    print("Listo:", montar(a.salida, muda), f"({tl['duracion']:.1f} s)")


if __name__ == "__main__":
    main()
