"""Consigue la imagen de cada escena.

Orden: Cloudflare Workers AI (FLUX) -> Pexels -> imagen de reemplazo.
Todas las imágenes salen en 1920x1080, recortadas al centro.
"""
import base64
import io
import os
import random

import requests
from PIL import Image, ImageDraw, ImageFilter

ANCHO, ALTO = 1920, 1080
MODELOS_CF = [
    "@cf/black-forest-labs/flux-1-schnell",
]


def _ajustar(img: Image.Image) -> Image.Image:
    img = img.convert("RGB")
    r = max(ANCHO / img.width, ALTO / img.height)
    img = img.resize((round(img.width * r), round(img.height * r)), Image.LANCZOS)
    x = (img.width - ANCHO) // 2
    y = (img.height - ALTO) // 2
    img = img.crop((x, y, x + ANCHO, y + ALTO))
    return img.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))


def cloudflare(prompt: str) -> Image.Image | None:
    cuenta = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not cuenta or not token:
        return None
    for modelo in MODELOS_CF:
        url = f"https://api.cloudflare.com/client/v4/accounts/{cuenta}/ai/run/{modelo}"
        try:
            r = requests.post(url, headers={"Authorization": f"Bearer {token}"},
                              json={"prompt": prompt, "steps": 8, "seed": random.randint(1, 2**31)},
                              timeout=120)
            if r.headers.get("content-type", "").startswith("image/"):
                return Image.open(io.BytesIO(r.content))
            datos = r.json()
            b64 = (datos.get("result") or {}).get("image")
            if b64:
                return Image.open(io.BytesIO(base64.b64decode(b64)))
            print(f"  Cloudflare {modelo}: sin imagen -> {str(datos)[:300]}")
        except Exception as e:  # noqa: BLE001
            print(f"  Cloudflare {modelo} falló: {e}")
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


def conseguir(escena: dict, estilo: str, destino: str, semilla: int, sin_red: bool = False) -> str:
    if os.path.exists(destino):
        return "cache"
    img, origen = None, "reemplazo"
    if not sin_red:
        prompt = f"{escena['imagen']['prompt']}, {estilo}"
        img = cloudflare(prompt)
        origen = "cloudflare"
        if img is None:
            img, origen = pexels(escena["imagen"].get("pexels", "")), "pexels"
    if img is None:
        img, origen = reemplazo(escena["voz"], semilla), "reemplazo"
    _ajustar(img).save(destino, quality=94)
    return origen
