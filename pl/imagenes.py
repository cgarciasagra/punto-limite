"""Consigue la imagen de cada escena.

Orden: Cloudflare FLUX.2 klein (16:9 nativo y con referencias de personaje)
-> Cloudflare FLUX.1 schnell -> Pexels -> imagen de reemplazo.
Todas las imágenes salen en 1920x1080, recortadas al centro.

Personajes fijos: cada personaje del episodio tiene un retrato de referencia
que se genera una sola vez y se le pasa al modelo en cada escena donde aparece,
para que la cara y la ropa no cambien de una toma a otra.
"""
import base64
import io
import os
import random
import zlib

import requests
from PIL import Image, ImageDraw, ImageFilter

ANCHO, ALTO = 1920, 1080
MODELO_KLEIN = os.environ.get("PL_MODELO_IMAGEN", "@cf/black-forest-labs/flux-2-klein-9b")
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
    print(f"  Cloudflare {modelo}: sin imagen -> {ULTIMO_ERROR[modelo]}")
    return None


def klein(prompt: str, semilla: int, referencias: list[str] | None = None,
          ancho: int = GEN_ANCHO, alto: int = GEN_ALTO) -> Image.Image | None:
    """FLUX.2 klein: formato libre y hasta 4 imágenes de referencia (multipart)."""
    cred = _credenciales()
    if not cred:
        return None
    url = f"https://api.cloudflare.com/client/v4/accounts/{cred[0]}/ai/run/{MODELO_KLEIN}"
    campos = {"prompt": (None, prompt[:2048]), "width": (None, str(ancho)), "height": (None, str(alto)),
              "seed": (None, str(semilla))}
    for i, ref in enumerate((referencias or [])[:4]):
        im = Image.open(ref).convert("RGB")
        im.thumbnail((512, 512))
        b = io.BytesIO(); im.save(b, "JPEG", quality=90)
        campos[f"input_image_{i}"] = (f"ref{i}.jpg", b.getvalue(), "image/jpeg")
    for intento in range(2):
        try:
            r = requests.post(url, headers={"Authorization": f"Bearer {cred[1]}"}, files=campos, timeout=180)
            img = _imagen_de_respuesta(r, MODELO_KLEIN)
            if img is not None or r.status_code in (400, 401, 403, 404):
                return img
        except Exception as e:  # noqa: BLE001
            ULTIMO_ERROR[MODELO_KLEIN] = str(e)
            print(f"  Cloudflare {MODELO_KLEIN} falló: {e}")
    return None


def schnell(prompt: str, semilla: int) -> Image.Image | None:
    cred = _credenciales()
    if not cred:
        return None
    url = f"https://api.cloudflare.com/client/v4/accounts/{cred[0]}/ai/run/{MODELO_SCHNELL}"
    try:
        r = requests.post(url, headers={"Authorization": f"Bearer {cred[1]}"},
                          json={"prompt": prompt[:2048], "steps": 8, "seed": semilla}, timeout=120)
        return _imagen_de_respuesta(r, MODELO_SCHNELL)
    except Exception as e:  # noqa: BLE001
        print(f"  Cloudflare {MODELO_SCHNELL} falló: {e}")
        return None


def cloudflare(prompt: str, semilla: int, referencias: list[str] | None = None) -> tuple[Image.Image | None, str]:
    img = klein(prompt, semilla, referencias)
    if img is not None:
        return img, "flux2-klein" + (f"+{len(referencias)}ref" if referencias else "")
    img = schnell(prompt, semilla)
    return img, "flux1-schnell"


def retrato_personaje(pid: str, datos: dict, estilo: str, dir_sal: str, sin_red: bool) -> str | None:
    """Genera (una vez) el retrato de referencia de un personaje."""
    destino = os.path.join(dir_sal, f"personaje_{pid}.jpg")
    if os.path.exists(destino):
        return destino
    if datos.get("retrato"):  # retrato real de época, si existe
        ruta = datos["retrato"]
        if os.path.exists(ruta):
            Image.open(ruta).convert("RGB").save(destino, quality=94)
            return destino
    if sin_red:
        return None
    prompt = (f"character reference portrait, head and shoulders, neutral background, {datos['descripcion']}, "
              f"{estilo}")
    img = klein(prompt, semilla_fija("personaje:" + pid), ancho=768, alto=768)
    if img is None:
        return None
    img.convert("RGB").save(destino, quality=94)
    return destino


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


def conseguir(escena: dict, estilo: str, destino: str, semilla: int, sin_red: bool = False,
              personajes: dict | None = None, refs: dict | None = None, variante: int = 0) -> str:
    marca = destino + ".origen"
    if os.path.exists(destino):
        return open(marca).read().strip() if os.path.exists(marca) else "cache"
    img, origen = None, "reemplazo"
    if not sin_red:
        quienes = escena.get("personajes") or []
        descr = "; ".join(f"{(personajes or {})[p]['descripcion']}" for p in quienes if p in (personajes or {}))
        prompt = escena["imagen"]["prompt"]
        if descr:
            prompt += f". Characters (keep identical to the reference images): {descr}"
        prompt += f", {estilo}"
        referencias = [refs[p] for p in quienes if refs and refs.get(p)]
        img, origen = cloudflare(prompt, semilla_fija(escena["id"] + escena["imagen"]["prompt"] + str(variante or "")), referencias)
        if img is None:
            img, origen = pexels(escena["imagen"].get("pexels", "")), "pexels"
    if img is None:
        img, origen = reemplazo(escena["voz"], semilla), "reemplazo"
    _ajustar(img).save(destino, quality=94)
    with open(marca, "w") as f:
        f.write(origen)
    return origen
