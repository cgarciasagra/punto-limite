"""Tomas MAPA_DATO dibujadas por el sistema (sin IA): cifras, fechas, fichas, citas, líneas de tiempo, expedientes
y mapas reales. Todo el texto sale bien escrito porque lo dibuja el código, no el modelo de imágenes.

Cada cuadro es una imagen 1920x1080 con la estética del canal (fondo oscuro con textura, hueso y acento ladrillo).
Los mapas usan teselas de OpenStreetMap (con atribución) y geocodificación de Nominatim, con caché; si no hay red,
se dibuja un mapa esquemático con los mismos puntos.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import time

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
F_SANS = os.path.join(RAIZ, "assets", "fonts", "Montserrat[wght].ttf")
F_SERIF = os.path.join(RAIZ, "assets", "fonts", "CrimsonText-Regular.ttf")
W, H = 1920, 1080
HUESO, ACENTO, CALMO, FONDO = (233, 228, 218), (169, 80, 63), (185, 179, 166), (13, 14, 16)
TIPOS = {"dato", "fecha", "ficha", "cita", "linea_tiempo", "expediente", "mapa"}
UA = "PuntoLimite-documentales/1.0 (github.com/cgarciasagra/punto-limite)"


def _fuente(tam: int, peso: int = 700, serif: bool = False) -> ImageFont.FreeTypeFont:
    try:
        f = ImageFont.truetype(F_SERIF if serif else F_SANS, tam)
        if not serif:
            try:
                f.set_variation_by_axes([peso])
            except Exception:
                pass
        return f
    except OSError:
        return ImageFont.load_default()


def _lienzo(semilla: str) -> Image.Image:
    """Fondo oscuro con viñeta y grano, distinto en cada cuadro pero de la misma familia."""
    rnd = random.Random(semilla)
    base = Image.new("RGB", (W // 4, H // 4), FONDO)
    px = base.load()
    for y in range(base.height):
        for x in range(base.width):
            n = rnd.randint(-6, 6)
            px[x, y] = tuple(max(0, min(255, c + n)) for c in FONDO)
    base = base.resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(3))
    vin = Image.new("L", (W, H), 0)
    ImageDraw.Draw(vin).ellipse([-W * .25, -H * .35, W * 1.25, H * 1.35], fill=255)
    vin = vin.filter(ImageFilter.GaussianBlur(220))
    luz = Image.new("RGB", (W, H), (30, 30, 32))
    return Image.composite(luz, base, vin)


def _envolver(d: ImageDraw.ImageDraw, texto: str, fuente, ancho: int) -> list[str]:
    lineas, act = [], ""
    for p in str(texto).split():
        if d.textlength((act + " " + p).strip(), font=fuente) <= ancho:
            act = (act + " " + p).strip()
        else:
            if act:
                lineas.append(act)
            act = p
    return lineas + ([act] if act else [])


def _ajustar(d, texto, ancho, tam_max, tam_min=40, peso=800, serif=False, max_lineas=2):
    """La fuente más grande que entra en el ancho en hasta max_lineas líneas."""
    for tam in range(tam_max, tam_min - 1, -4):
        f = _fuente(tam, peso, serif)
        ls = _envolver(d, texto, f, ancho)
        if len(ls) <= max_lineas:
            return f, ls
    f = _fuente(tam_min, peso, serif)
    return f, _envolver(d, texto, f, ancho)[:max_lineas]


def _linea(d, x, y, largo, color=ACENTO, grosor=6):
    d.rectangle([x, y, x + largo, y + grosor], fill=color)


def _pie(d, texto):
    if texto:
        d.text((150, H - 120), str(texto).upper(), font=_fuente(26, 600), fill=CALMO)


def _dato(c: dict, img: Image.Image) -> None:
    d = ImageDraw.Draw(img)
    f, ls = _ajustar(d, c.get("valor", ""), W - 300, 230, 90, 850, max_lineas=2)
    y = 300 if len(ls) == 1 else 220
    for l in ls:
        d.text((150, y), l, font=f, fill=HUESO)
        y += f.size + 10
    _linea(d, 150, y + 20, 260)
    f2, ls2 = _ajustar(d, c.get("etiqueta", ""), W - 300, 64, 36, 600, max_lineas=2)
    for i, l in enumerate(ls2):
        d.text((150, y + 60 + i * (f2.size + 8)), l.upper(), font=f2, fill=CALMO)
    _pie(d, c.get("sub"))


def _fecha(c: dict, img: Image.Image) -> None:
    d = ImageDraw.Draw(img)
    f, ls = _ajustar(d, c.get("fecha", ""), W - 300, 170, 80, 850, max_lineas=2)
    y = 330
    for l in ls:
        d.text((150, y), l.upper(), font=f, fill=HUESO)
        y += f.size + 6
    _linea(d, 150, y + 24, 200)
    if c.get("lugar"):
        d.text((150, y + 64), str(c["lugar"]).upper(), font=_fuente(56, 600), fill=CALMO)
    _pie(d, c.get("sub"))


def _silueta(d, cx, cy, esc, color):
    d.ellipse([cx - 60 * esc, cy - 230 * esc, cx + 60 * esc, cy - 100 * esc], fill=color)
    d.rounded_rectangle([cx - 130 * esc, cy - 90 * esc, cx + 130 * esc, cy + 200 * esc], radius=int(90 * esc), fill=color)


def _ficha(c: dict, img: Image.Image) -> None:
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([150, 220, 620, 860], radius=12, fill=(24, 25, 28), outline=(60, 58, 54), width=2)
    _silueta(d, 385, 640, 1.2, (52, 52, 55))
    x = 700
    f, ls = _ajustar(d, c.get("nombre", ""), W - x - 150, 110, 56, 850, max_lineas=2)
    y = 260
    for l in ls:
        d.text((x, y), l.upper(), font=f, fill=HUESO)
        y += f.size + 6
    if c.get("apodo"):
        d.text((x, y + 14), f"«{c['apodo']}»", font=_fuente(64, 400, serif=True), fill=ACENTO)
        y += 100
    _linea(d, x, y + 24, 220)
    y += 70
    for dato in (c.get("datos") or [])[:4]:
        for l in _envolver(d, str(dato), _fuente(42, 500), W - x - 150)[:2]:
            d.text((x, y), l, font=_fuente(42, 500), fill=CALMO)
            y += 54
        y += 14


def _cita(c: dict, img: Image.Image) -> None:
    d = ImageDraw.Draw(img)
    d.text((140, 150), "“", font=_fuente(300, 400, serif=True), fill=ACENTO)
    f, ls = _ajustar(d, c.get("texto", ""), W - 380, 86, 44, 400, serif=True, max_lineas=5)
    y = 340
    for l in ls:
        d.text((200, y), l, font=f, fill=HUESO)
        y += int(f.size * 1.25)
    if c.get("fuente"):
        _linea(d, 200, y + 30, 160)
        d.text((200, y + 60), str(c["fuente"]).upper(), font=_fuente(32, 600), fill=CALMO)


def _linea_tiempo(c: dict, img: Image.Image) -> None:
    d = ImageDraw.Draw(img)
    evs = (c.get("eventos") or [])[:5]
    if c.get("titulo"):
        d.text((150, 170), str(c["titulo"]).upper(), font=_fuente(48, 700), fill=CALMO)
    y = 560
    d.rectangle([150, y - 2, W - 150, y + 2], fill=(90, 88, 84))
    n = max(1, len(evs))
    for i, ev in enumerate(evs):
        x = 150 + (W - 300) * (i + .5) / n
        col = ACENTO if i == len(evs) - 1 else HUESO
        d.ellipse([x - 14, y - 14, x + 14, y + 14], fill=col)
        cuando = str(ev.get("cuando", ""))
        fc = _fuente(52 if len(cuando) < 10 else 40, 800)
        d.text((x - d.textlength(cuando, font=fc) / 2, y - 110), cuando, font=fc, fill=col)
        fq = _fuente(34, 500)
        for j, l in enumerate(_envolver(d, str(ev.get("que", "")), fq, int((W - 300) / n) - 30)[:3]):
            d.text((x - d.textlength(l, font=fq) / 2, y + 50 + j * 44), l, font=fq, fill=CALMO)


def _expediente(c: dict, img: Image.Image) -> None:
    d = ImageDraw.Draw(img)
    papel = (226, 218, 200)
    hoja = Image.new("RGB", (1100, 820), papel)
    dh = ImageDraw.Draw(hoja)
    dh.text((80, 70), str(c.get("titulo", "")).upper(), font=_fuente(52, 800), fill=(30, 26, 22))
    dh.rectangle([80, 150, 380, 156], fill=ACENTO)
    y = 210
    for l in (c.get("lineas") or [])[:6]:
        for t in _envolver(dh, str(l), _fuente(40, 500, serif=True), 940)[:2]:
            dh.text((80, y), t, font=_fuente(40, 500, serif=True), fill=(45, 40, 34))
            y += 54
        y += 18
    if c.get("sello"):
        s = Image.new("RGBA", (520, 140), (0, 0, 0, 0))
        ds = ImageDraw.Draw(s)
        ds.rounded_rectangle([4, 4, 516, 136], radius=10, outline=ACENTO + (230,), width=8)
        fs = _fuente(54, 850)
        tx = str(c["sello"]).upper()[:16]
        ds.text(((520 - ds.textlength(tx, font=fs)) / 2, 36), tx, font=fs, fill=ACENTO + (230,))
        s = s.rotate(-8, expand=True, resample=Image.BICUBIC)
        hoja.paste(s, (560, 600), s)
    hoja = hoja.rotate(1.6, expand=True, resample=Image.BICUBIC, fillcolor=FONDO)
    sombra = Image.new("L", hoja.size, 0)
    ImageDraw.Draw(sombra).rectangle([20, 20, hoja.width - 20, hoja.height - 20], fill=170)
    sombra = sombra.filter(ImageFilter.GaussianBlur(28))
    x, y = (W - hoja.width) // 2, (H - hoja.height) // 2
    img.paste((0, 0, 0), (x + 24, y + 30), sombra)
    img.paste(hoja, (x, y))


# ---------- mapas
def _geocodificar(lugar: str, cache: str, sin_red: bool) -> tuple[float, float] | None:
    db = {}
    if os.path.exists(cache):
        try:
            db = json.load(open(cache))
        except ValueError:
            db = {}
    if lugar in db:
        return tuple(db[lugar]) if db[lugar] else None
    if sin_red:
        return None
    pos = None
    try:
        import requests
        r = requests.get("https://nominatim.openstreetmap.org/search", timeout=20, headers={"User-Agent": UA},
                         params={"q": lugar, "format": "json", "limit": 1})
        time.sleep(1.1)  # política de uso de Nominatim: una consulta por segundo
        if r.ok and r.json():
            pos = (float(r.json()[0]["lat"]), float(r.json()[0]["lon"]))
    except Exception:
        pos = None
    db[lugar] = pos
    json.dump(db, open(cache, "w"))
    return pos


def _tesela(z, x, y, dir_cache, sin_red):
    f = os.path.join(dir_cache, f"osm_{z}_{x}_{y}.png")
    if os.path.exists(f):
        return Image.open(f).convert("RGB")
    if sin_red:
        return None
    try:
        import requests
        r = requests.get(f"https://tile.openstreetmap.org/{z}/{x}/{y}.png", timeout=20, headers={"User-Agent": UA})
        if not r.ok:
            return None
        open(f, "wb").write(r.content)
        return Image.open(f).convert("RGB")
    except Exception:
        return None


def _a_pixel(lat, lon, z):
    n = 256 * 2 ** z
    x = (lon + 180) / 360 * n
    y = (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def _mapa(c: dict, img: Image.Image, dir_cache: str, sin_red: bool) -> None:
    d = ImageDraw.Draw(img)
    puntos = []
    for l in (c.get("lugares") or [])[:6]:
        nombre = l if isinstance(l, str) else l.get("nombre", "")
        consulta = l if isinstance(l, str) else (l.get("buscar") or nombre)
        pos = _geocodificar(consulta, os.path.join(dir_cache, "geocodificacion.json"), sin_red)
        if pos:
            puntos.append((nombre, pos))
    con_teselas = False
    if puntos:
        lats, lons = [p[1][0] for p in puntos], [p[1][1] for p in puntos]
        z = 16
        while z > 3:  # el zoom más cercano en el que entran todos los puntos con margen
            xs, ys = zip(*[_a_pixel(a, o, z) for a, o in zip(lats, lons)])
            if max(xs) - min(xs) < W * .6 and max(ys) - min(ys) < H * .55:
                break
            z -= 1
        if len(puntos) == 1:
            z = min(z, int(c.get("zoom") or 15))
        cx, cy = _a_pixel(sum(lats) / len(lats), sum(lons) / len(lons), z)
        x0, y0 = cx - W / 2, cy - H / 2
        base = Image.new("RGB", (W, H), FONDO)
        ok = 0
        for tx in range(int(x0 // 256), int((x0 + W) // 256) + 1):
            for ty in range(int(y0 // 256), int((y0 + H) // 256) + 1):
                t = _tesela(z, tx % (2 ** z), ty, dir_cache, sin_red)
                if t:
                    base.paste(t, (int(tx * 256 - x0), int(ty * 256 - y0)))
                    ok += 1
        if ok:
            con_teselas = True
            gris = ImageOps.grayscale(base)
            gris = ImageOps.autocontrast(ImageOps.invert(gris), cutoff=2)
            oscuro = ImageOps.colorize(gris, black=(10, 11, 13), white=(120, 116, 108))
            img.paste(Image.blend(Image.new("RGB", (W, H), FONDO), oscuro, .85))
            d = ImageDraw.Draw(img)
        pix = [((_a_pixel(a, o, z)[0] - x0), (_a_pixel(a, o, z)[1] - y0)) for _, (a, o) in puntos]
    else:
        pix = []
    if not con_teselas:  # sin red o sin coordenadas: esquema con los mismos nombres
        n = max(1, len(c.get("lugares") or []))
        pix = pix or [(W * (.25 + .5 * i / max(1, n - 1)) if n > 1 else W / 2, H * (.45 + .12 * ((i % 2) * 2 - 1)))
                      for i in range(n)]
        puntos = puntos or [((l if isinstance(l, str) else l.get("nombre", "")), None) for l in c.get("lugares") or []]
        for gx in range(0, W, 120):
            d.line([gx, 0, gx, H], fill=(24, 25, 28))
        for gy in range(0, H, 120):
            d.line([0, gy, W, gy], fill=(24, 25, 28))
    if c.get("ruta") and len(pix) > 1:
        d.line(pix, fill=ACENTO, width=8, joint="curve")
    fl = _fuente(38, 750)
    for i, ((nombre, _), (x, y)) in enumerate(zip(puntos, pix)):
        col = ACENTO if i == 0 else HUESO
        d.ellipse([x - 18, y - 18, x + 18, y + 18], fill=col, outline=FONDO, width=4)
        tx = str(nombre).upper()
        ancho = d.textlength(tx, font=fl)
        lx = x + 30 if x + 30 + ancho < W - 60 else x - 30 - ancho  # la etiqueta nunca se sale del cuadro
        caja = d.textbbox((lx, y - 24), tx, font=fl)
        d.rectangle([caja[0] - 12, caja[1] - 8, caja[2] + 12, caja[3] + 8], fill=(10, 11, 13))
        d.text((lx, y - 24), tx, font=fl, fill=HUESO)
    if c.get("titulo"):
        ft = _fuente(56, 800)
        caja = d.textbbox((150, 110), str(c["titulo"]).upper(), font=ft)
        d.rectangle([caja[0] - 20, caja[1] - 16, caja[2] + 20, caja[3] + 16], fill=(10, 11, 13))
        d.text((150, 110), str(c["titulo"]).upper(), font=ft, fill=HUESO)
    if con_teselas:
        d.text((W - 420, H - 50), "© OpenStreetMap contributors", font=_fuente(22, 500), fill=CALMO)


def dibujar(c: dict, destino: str, dir_cache: str = "", sin_red: bool = False) -> str | None:
    """Dibuja el cuadro `c` ({"tipo": ...}) en destino. Devuelve el destino o None si el tipo no existe."""
    tipo = (c or {}).get("tipo")
    if tipo not in TIPOS:
        return None
    clave = hashlib.md5(json.dumps(c, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
    marca = destino + ".cuadro"
    if os.path.exists(destino) and os.path.exists(marca) and open(marca).read() == clave:
        return destino
    img = _lienzo(clave)
    if tipo == "mapa":
        _mapa(c, img, dir_cache or os.path.dirname(destino), sin_red)
    else:
        {"dato": _dato, "fecha": _fecha, "ficha": _ficha, "cita": _cita, "linea_tiempo": _linea_tiempo,
         "expediente": _expediente}[tipo](c, img)
    img.save(destino, quality=93)
    open(marca, "w").write(clave)
    open(destino + ".origen", "w").write("cuadro")
    return destino
