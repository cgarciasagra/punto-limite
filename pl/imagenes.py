"""Consigue la imagen de cada escena.

Orden: Cloudflare FLUX.2 klein (16:9 nativo y con referencias de personaje)
-> Cloudflare FLUX.1 schnell -> Wikimedia Commons -> Pexels (si hay clave) -> imagen de reemplazo.

Una escena también puede pedir una imagen REAL de archivo (grabado, mapa, documento, foto de época)
con `imagen: {commons: "términos de búsqueda"}`: se busca primero en Wikimedia Commons, solo con
licencias libres (dominio público, CC0, CC BY, CC BY-SA), y el crédito queda registrado para la descripción.
Todas las imágenes salen en 1920x1080, recortadas al centro.

Personajes fijos: cada personaje del episodio tiene un retrato de referencia
que se genera una sola vez y se le pasa al modelo en cada escena donde aparece,
para que la cara y la ropa no cambien de una toma a otra.
"""
import base64
import io
import os
import random
import re
import zlib

import requests
from PIL import Image, ImageDraw, ImageFilter

ANCHO, ALTO = 1920, 1080
# klein-4b: 16:9 nativo y referencias de personaje a ~160 neuronas por imagen (la cuota gratis es 10.000/día,
# o sea ~60 imágenes diarias). klein-9b se ve un poco mejor pero gasta ~1.400 por imagen (7 por día).
MODELO_KLEIN = os.environ.get("PL_MODELO_IMAGEN", "@cf/black-forest-labs/flux-2-klein-4b")
# Mejor modelo, solo para la versión final de la portada que apruebes
MODELO_PORTADA = os.environ.get("PL_MODELO_PORTADA", "@cf/black-forest-labs/flux-2-dev")
# Modelo grande: solo para rehacer escenas con caras cuando el chico salió flojo (ver producir._imagen_con_control)
MODELO_GRANDE = os.environ.get("PL_MODELO_GRANDE", "@cf/black-forest-labs/flux-2-klein-9b")
NEURONAS = {"flux2-klein": 160, "flux2-klein-9b": 1450, "flux1-schnell": 60, "gemini": 0}
CUPO_AGOTADO = {"cloudflare": False, "gemini": False}
GASTO = {"neuronas": 0, "imagenes": 0}


class CupoAgotado(RuntimeError):
    """Se terminó la cuota gratis del día: la producción se pausa y sigue al día siguiente."""
MODELO_SCHNELL = "@cf/black-forest-labs/flux-1-schnell"
# 16:9 en múltiplos de 16; se escala a 1920x1080 al final.
GEN_ANCHO, GEN_ALTO = 1536, 864
ULTIMO_ERROR = {}


def semilla_fija(texto: str) -> int:
    """La misma escena da siempre la misma imagen (reproducible y sin gastar cuota de más)."""
    return zlib.crc32(texto.encode()) % 2_000_000_000 + 1


def _ajustar(img: Image.Image) -> Image.Image:
    img = img.convert("RGB")
    r = max(ANCHO / img.width, ALTO / img.height)
    img = img.resize((round(img.width * r), round(img.height * r)), Image.LANCZOS)
    x = (img.width - ANCHO) // 2
    y = (img.height - ALTO) // 2
    img = img.crop((x, y, x + ANCHO, y + ALTO))
    return img.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))


def _credenciales():
    cuenta = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    return (cuenta, token) if cuenta and token else None


def _imagen_de_respuesta(r: requests.Response, modelo: str) -> Image.Image | None:
    if r.headers.get("content-type", "").startswith("image/"):
        return Image.open(io.BytesIO(r.content))
    try:
        datos = r.json()
    except ValueError:
        datos = {"texto": r.text[:300]}
    b64 = (datos.get("result") or {}).get("image") if isinstance(datos, dict) else None
    if b64:
        return Image.open(io.BytesIO(base64.b64decode(b64)))
    ULTIMO_ERROR[modelo] = f"HTTP {r.status_code}: {str(datos)[:300]}"
    if r.status_code == 429 and "daily free allocation" in str(datos):
        CUPO_AGOTADO["cloudflare"] = True
    print(f"  Cloudflare {modelo}: sin imagen -> {ULTIMO_ERROR[modelo]}")
    return None


def klein(prompt: str, semilla: int, referencias: list[str] | None = None,
          ancho: int = GEN_ANCHO, alto: int = GEN_ALTO, modelo: str | None = None,
          extra: dict | None = None) -> Image.Image | None:
    """FLUX.2 klein: formato libre y hasta 4 imágenes de referencia (multipart)."""
    cred = _credenciales()
    if not cred or CUPO_AGOTADO["cloudflare"]:
        return None
    MODELO = modelo or MODELO_KLEIN
    url = f"https://api.cloudflare.com/client/v4/accounts/{cred[0]}/ai/run/{MODELO}"
    campos = {"prompt": (None, prompt[:2048]), "width": (None, str(ancho)), "height": (None, str(alto)),
              "seed": (None, str(semilla))}
    for k, v in (extra or {}).items():
        campos[k] = (None, str(v))
    for i, ref in enumerate((referencias or [])[:4]):
        im = Image.open(ref).convert("RGB")
        im.thumbnail((512, 512))
        b = io.BytesIO(); im.save(b, "JPEG", quality=90)
        campos[f"input_image_{i}"] = (f"ref{i}.jpg", b.getvalue(), "image/jpeg")
    for intento in range(2):
        try:
            r = requests.post(url, headers={"Authorization": f"Bearer {cred[1]}"}, files=campos, timeout=180)
            img = _imagen_de_respuesta(r, MODELO)
            if img is not None or r.status_code in (400, 401, 403, 404, 429):
                return img
        except Exception as e:  # noqa: BLE001
            ULTIMO_ERROR[MODELO] = str(e)
            print(f"  Cloudflare {MODELO} falló: {e}")
    return None


def schnell(prompt: str, semilla: int) -> Image.Image | None:
    cred = _credenciales()
    if not cred or CUPO_AGOTADO["cloudflare"]:
        return None
    url = f"https://api.cloudflare.com/client/v4/accounts/{cred[0]}/ai/run/{MODELO_SCHNELL}"
    try:  # schnell no acepta semilla
        r = requests.post(url, headers={"Authorization": f"Bearer {cred[1]}"},
                          json={"prompt": prompt[:2048], "steps": 6}, timeout=120)
        return _imagen_de_respuesta(r, MODELO_SCHNELL)
    except Exception as e:  # noqa: BLE001
        print(f"  Cloudflare {MODELO_SCHNELL} falló: {e}")
        return None


def gemini_imagen(prompt: str) -> Image.Image | None:
    """Respaldo cuando Cloudflare no puede: el modelo de imágenes de Gemini, si el plan gratis lo permite."""
    from . import ia
    if CUPO_AGOTADO["gemini"] or not ia.claves("gemini"):
        return None
    modelo = os.environ.get("PL_GEMINI_IMAGEN", "gemini-2.5-flash-image")
    cuerpo = {"contents": [{"parts": [{"text": prompt[:3000]}]}],
              "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "16:9"}}}
    for clave in ia.claves("gemini"):
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                              headers={"x-goog-api-key": clave}, json=cuerpo, timeout=120)
            if r.status_code == 429:  # sin cupo de imágenes en el plan gratis: no insistir con otras claves
                CUPO_AGOTADO["gemini"] = True
                return None
            if r.status_code in (401, 403):
                continue
            if r.status_code != 200:
                ULTIMO_ERROR[modelo] = f"HTTP {r.status_code}: {r.text[:200]}"
                return None
            for p in r.json()["candidates"][0]["content"]["parts"]:
                datos = p.get("inlineData") or p.get("inline_data")
                if datos:
                    return Image.open(io.BytesIO(base64.b64decode(datos["data"])))
            return None
        except Exception as e:  # noqa: BLE001
            ULTIMO_ERROR[modelo] = str(e)
            return None
    return None


def cloudflare(prompt: str, semilla: int, referencias: list[str] | None = None,
               grande: bool = False) -> tuple[Image.Image | None, str]:
    if grande:
        img = klein(prompt, semilla, referencias, modelo=MODELO_GRANDE)
        if img is not None:
            GASTO["neuronas"] += NEURONAS["flux2-klein-9b"]
            GASTO["imagenes"] += 1
            GASTO["grandes"] = GASTO.get("grandes", 0) + 1
            return img, "flux2-klein-9b" + (f"+{len(referencias)}ref" if referencias else "")
        return None, "reemplazo"
    img = klein(prompt, semilla, referencias)
    if img is not None:
        origen = "flux2-klein" + (f"+{len(referencias)}ref" if referencias else "")
    else:
        img, origen = schnell(prompt, semilla), "flux1-schnell"
    if img is None:
        img, origen = gemini_imagen(prompt), "gemini"
    if img is not None:
        GASTO["neuronas"] += NEURONAS.get(origen.split("+")[0], 0)
        GASTO["imagenes"] += 1
        return img, origen
    if CUPO_AGOTADO["cloudflare"] and (CUPO_AGOTADO["gemini"] or not os.environ.get("GEMINI_API_KEY")):
        raise CupoAgotado("Se agotó la cuota gratis de imágenes del día")
    return None, "flux1-schnell"


_NUM_GRUPO = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}


def tamano_grupo(datos: dict) -> int | None:
    """Si el personaje es un grupo ('five 1860s sailors...'), cuántos son."""
    m = re.match(r"\s*(two|three|four|five|six|seven|eight|\d+)\b", (datos.get("descripcion") or "").lower())
    return (_NUM_GRUPO.get(m.group(1)) or int(m.group(1))) if m else None


def _cabe_grupo(datos: dict, personas) -> bool:
    """Un retrato de grupo de 5 no sirve de referencia para una imagen de 3: arrastraría a los 5."""
    n = tamano_grupo(datos)
    return not (n and isinstance(personas, int) and personas != n)


def retrato_personaje(pid: str, datos: dict, estilo: str, dir_sal: str, sin_red: bool) -> str | None:
    """Genera (una vez) el retrato de referencia de un personaje."""
    import hashlib
    firma = hashlib.md5((datos.get("descripcion", "") + "|r2").encode()).hexdigest()[:6]
    destino = os.path.join(dir_sal, f"personaje_{pid}_{firma}.jpg")  # si cambia la descripción, se rehace
    if os.path.exists(destino):
        return destino
    if datos.get("retrato"):  # retrato real de época, si existe
        ruta = datos["retrato"]
        if os.path.exists(ruta):
            Image.open(ruta).convert("RGB").save(destino, quality=94)
            return destino
    if sin_red:
        return None
    d = datos["descripcion"]
    n = tamano_grupo(datos)
    if n:  # retrato de grupo: todos visibles, cantidad exacta
        prompt = (f"group reference photo of EXACTLY {n} grown adult men standing side by side in one row, all {n} "
                  f"faces fully visible, every man clearly different, {d}, no children, no teenagers, no boys, "
                  f"no women, {estilo}")
        ancho, alto = 1024, 576
    else:
        prompt = (f"character reference portrait, head and shoulders, neutral background, {d}, adult, {estilo}")
        ancho, alto = 768, 768
    # el retrato es el molde de todas las imágenes: se revisa (cantidad, adultos, caras distintas) y se rehace
    for intento in range(3):
        img = klein(prompt, semilla_fija("personaje:" + pid + firma + str(intento or "")), ancho=ancho, alto=alto)
        if img is None and CUPO_AGOTADO["cloudflare"]:
            raise CupoAgotado("Se agotó la cuota gratis de imágenes del día")
        if img is None:
            return None
        img.convert("RGB").save(destino, quality=94)
        problema = _revisar_retrato(destino, d, n)
        if not problema:
            break
        print(f"  personaje {pid}: retrato descartado ({problema}), pruebo otro")
    return destino


def _revisar_retrato(ruta: str, descripcion: str, n: int | None) -> str | None:
    try:
        from . import ia
        r = ia.pedir("ojo", "You are a strict casting director. Return JSON only.",
                     f"This is the reference image for: {descripcion}. "
                     + (f"It must show EXACTLY {n} people, all fully visible, all clearly different faces. " if n else
                        "It must show one person. ")
                     + ("If the description says adults (or does not mention children), any child or teenager is "
                        "ok=false. ")
                     + "Return {\"ok\": true/false, \"personas\": number, \"problemas\": [\"...\"]}.",
                     imagenes=[open(ruta, "rb").read()], como_json=True, tarea="retrato de referencia")
        if r.get("ok") is False:
            return "; ".join(r.get("problemas") or ["no coincide"])[:140]
    except Exception:  # noqa: BLE001
        pass
    return None


LICENCIAS_LIBRES = ("public domain", "pd", "cc0", "cc by", "cc-by", "cc by-sa", "cc-by-sa", "no restrictions")


def commons(consulta: str, destino_credito: str | None = None) -> Image.Image | None:
    """Busca en Wikimedia Commons una imagen horizontal con licencia libre. No necesita clave."""
    if not consulta:
        return None
    try:
        r = requests.get("https://commons.wikimedia.org/w/api.php", timeout=40,
                         headers={"User-Agent": "PuntoLimite/1.0 (documental educativo; contacto via GitHub)"},
                         params={"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
                                 "gsrsearch": f"{consulta} filetype:bitmap", "gsrlimit": 15, "prop": "imageinfo",
                                 "iiprop": "url|size|extmetadata", "iiurlwidth": 1920})
        paginas = sorted((r.json().get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
        for pg in paginas:
            info = (pg.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata") or {}
            licencia = (meta.get("LicenseShortName") or {}).get("value", "")
            if not any(l in licencia.lower() for l in LICENCIAS_LIBRES):
                continue
            if info.get("width", 0) < 900 or info.get("width", 0) < info.get("height", 1) * 1.05:
                continue  # muy chica o vertical
            url = info.get("thumburl") or info.get("url")
            img = Image.open(io.BytesIO(requests.get(url, timeout=60, headers={
                "User-Agent": "PuntoLimite/1.0"}).content))
            if destino_credito:
                autor = re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", "")).strip() or "Autor desconocido"
                with open(destino_credito, "w", encoding="utf-8") as f:
                    f.write(f"{pg.get('title', '').replace('File:', '')} · {autor} · {licencia} · "
                            f"{info.get('descriptionurl', '')}")
            return img
    except Exception as e:  # noqa: BLE001
        print(f"  Commons falló: {e}")
    return None


def pexels(consulta: str) -> Image.Image | None:
    clave = os.environ.get("PEXELS_API_KEY")
    if not clave or not consulta:
        return None
    try:
        r = requests.get("https://api.pexels.com/v1/search",
                         params={"query": consulta, "orientation": "landscape", "per_page": 5},
                         headers={"Authorization": clave}, timeout=30)
        fotos = r.json().get("photos") or []
        if not fotos:
            return None
        foto = fotos[0]
        img = requests.get(foto["src"]["large2x"], timeout=60).content
        return Image.open(io.BytesIO(img))
    except Exception as e:  # noqa: BLE001
        print(f"  Pexels falló: {e}")
        return None


def reemplazo(texto: str, semilla: int) -> Image.Image:
    """Imagen neutra para pruebas sin claves: degradado oscuro con horizonte."""
    rnd = random.Random(semilla)
    img = Image.new("RGB", (ANCHO, ALTO))
    d = ImageDraw.Draw(img)
    c1 = (rnd.randint(18, 40), rnd.randint(24, 45), rnd.randint(30, 55))
    c2 = (rnd.randint(60, 95), rnd.randint(70, 100), rnd.randint(80, 110))
    for y in range(ALTO):
        t = y / ALTO
        col = tuple(int(c2[i] * (1 - abs(t - 0.55) * 1.6) + c1[i] * abs(t - 0.55) * 1.6) for i in range(3))
        d.line([(0, y), (ANCHO, y)], fill=col)
    for i in range(6):
        y = 640 + i * 60
        d.line([(0, y), (ANCHO, y + rnd.randint(-30, 30))], fill=(15, 20, 26), width=3)
    d.ellipse([820, 380, 1100, 660], fill=(10, 12, 15))
    return img.filter(ImageFilter.GaussianBlur(2))


_INSTITUCIONES = [
    (r"\b(the\s+)?(real\s+)?Banco\s+R[ií]o(\s+branch)?\b", "a modern corner office building"),
    (r"\bPolic[ií]a\s+(Federal|Bonaerense)(\s+Argentina)?\b", "the police"),
    (r"\bGendarmer[ií]a(\s+Nacional)?\b", "gendarmerie"), (r"\bGrupo\s+Halc[oó]n\b", "police special forces"),
    (r"\bPolic[ií]a\b", "police"), (r"\bJoyer[ií]a\b", "jewelry store"),
]


def sin_rotulos(prompt: str) -> str:
    """Saca del prompt todo lo que el modelo convertiría en un cartel escrito: nombres de instituciones, textos
    entre comillas, palabras en MAYÚSCULAS y pedidos de letreros. Es el último paso antes del modelo: vale para
    toda imagen, venga de donde venga el prompt."""
    p = re.sub(r"[\"“”«»][^\"“”«»]{1,60}[\"“”«»]", "", prompt)
    p = re.sub(r"(?<=\s)'[^']{1,40}'", "", p)
    p = re.sub(r"(?i)\b(signs?|banners?|plaques?|posters?|placards?)\s+(reading|that reads?|saying|says)\s+[^,.;]*",
               r"\1", p)
    p = re.sub(r"(?i)\b(with|showing|bearing|reading|that reads|labeled|labelled|marked)\s+(the\s+)?"
               r"(words?|text|letters|lettering|sign|logo)\b[^,.;]*", "", p)
    p = re.sub(r"(?i)\b(lettering|inscription|signage)\b", "plain surfaces", p)
    for a, b in _INSTITUCIONES:
        p = re.sub(a, b, p, flags=re.I)
    p = re.sub(r"\b[A-ZÁÉÍÓÚÑ]{3,}\b", "", p)  # palabras en mayúsculas: el modelo las escribe tal cual
    # las prohibiciones con palabras violentas ("no gore, no blood, no dead bodies") disparan el filtro de
    # contenido de Cloudflare aunque digan "no": se sacan acá (el control visual ya las verifica)
    p = re.sub(r"(?i)\b(no|without|never)\s+(gore|blood|bloodshed|dead bodies|corpses?|bodies|violence|nudity|"
               r"weapons? pointed at people|wounds?|injur(y|ies))\b[^,.;]*[,;]?", "", p)
    p = re.sub(r"(?i)\b(gore|blood|corpses?|dead bodies)\b", "", p)
    p = re.sub(r"\s{2,}", " ", p).strip(" ,.")
    return p + ". Every sign, wall, paper and vehicle is blank, with no letters or numbers."


def conseguir(escena: dict, estilo: str, destino: str, semilla: int, sin_red: bool = False,
              personajes: dict | None = None, refs: dict | None = None, variante: int = 0,
              grande: bool = False) -> str:
    marca = destino + ".origen"
    if os.path.exists(destino):
        previo = open(marca).read().strip() if os.path.exists(marca) else "cache"
        if previo != "reemplazo" or sin_red:
            return previo
        os.remove(destino)  # era una imagen de relleno: se vuelve a intentar con la IA
    img, origen = None, "reemplazo"
    if not sin_red:
        quienes = escena.get("personajes") or []
        descr = "; ".join(f"{(personajes or {})[p]['descripcion']}" for p in quienes if p in (personajes or {}))
        prompt = escena["imagen"].get("prompt", "")
        if descr:
            prompt += f". Characters (keep identical to the reference images): {descr}"
        prompt += f", {estilo}"
        referencias = [refs[p] for p in quienes if refs and refs.get(p)
                       and _cabe_grupo((personajes or {}).get(p, {}), escena.get("personas"))]
        # lugares reales (foto del dueño): el edificio tiene que ser el de la foto, no uno inventado
        for lugar in escena.get("lugares") or []:
            ref = (refs or {}).get(f"lugar:{lugar}")
            if ref and len(referencias) < 4:
                referencias.append(ref)
                prompt = (f"The building/place must look exactly like the real one in the reference photo "
                          f"(same facade, colors and shape; its sign panels blank, without readable letters): {lugar.replace('_', ' ')}. ") + prompt
        prompt = sin_rotulos(prompt)
        credito = destino + ".credito"
        archivo = escena["imagen"].get("commons")
        if archivo:  # imagen real de archivo pedida a propósito
            img, origen = commons(archivo, credito), "commons"
        if img is None and escena["imagen"].get("prompt"):
            img, origen = cloudflare(prompt, semilla_fija(escena["id"] + escena["imagen"]["prompt"] + str(variante or "")),
                                     referencias, grande=grande)
            if img is None and not grande:
                # el filtro de contenido rechazó la combinación: se prueba una versión mínima y tranquila de la
                # misma imagen (primera oración del pedido, sin personajes de referencia)
                base = re.split(r"(?<=[.;])\s", escena["imagen"]["prompt"].strip())[0]
                seguro = sin_rotulos(f"Calm documentary photograph: {base}, {estilo}")
                print("  reintento con un pedido mínimo (el filtro rechazó el anterior)", flush=True)
                img, origen = cloudflare(seguro, semilla_fija(escena["id"] + "seguro"), None)
            if grande and img is None:
                return "reemplazo"  # el grande falló: se queda la versión del chico
        if img is None:
            img, origen = commons(escena["imagen"].get("respaldo") or escena["imagen"].get("pexels", ""), credito), "commons"
        if img is None:
            img, origen = pexels(escena["imagen"].get("pexels", "")), "pexels"
    if img is None:
        img, origen = reemplazo(escena["voz"], semilla), "reemplazo"
    _ajustar(img).save(destino, quality=94)
    with open(marca, "w") as f:
        f.write(origen)
    return origen


def ajustar_foto(origen: str, destino: str, ancho: int = 1920, alto: int = 1080) -> None:
    """Lleva una foto del dueño a 16:9 sin recortarle caras: la foto entera al centro y, de fondo, la misma
    foto ampliada y desenfocada (si ya es apaisada, se recorta apenas para llenar)."""
    im = Image.open(origen).convert("RGB")
    r = im.width / im.height
    if 1.6 <= r <= 1.95:
        esc = max(ancho / im.width, alto / im.height)
        im = im.resize((round(im.width * esc), round(im.height * esc)), Image.LANCZOS)
        x, y = (im.width - ancho) // 2, (im.height - alto) // 2
        im.crop((x, y, x + ancho, y + alto)).save(destino, quality=93)
        return
    fondo = im.resize((ancho, round(ancho / r)) if r < ancho / alto else (round(alto * r), alto), Image.LANCZOS)
    x, y = (fondo.width - ancho) // 2, (fondo.height - alto) // 2
    fondo = fondo.crop((x, y, x + ancho, y + alto)).filter(ImageFilter.GaussianBlur(28))
    fondo = Image.eval(fondo, lambda v: int(v * 0.55))
    esc = min(ancho / im.width, alto / im.height)
    frente = im.resize((round(im.width * esc), round(im.height * esc)), Image.LANCZOS)
    fondo.paste(frente, ((ancho - frente.width) // 2, (alto - frente.height) // 2))
    fondo.save(destino, quality=93)
