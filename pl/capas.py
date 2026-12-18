"""Capas 2.5D reales: el sujeto recortado adelante y, atrás, un fondo limpio generado por IA.

Para cada imagen con un sujeto claro (barco, personas, objetos) se le pide a FLUX.2 klein la misma escena
SIN el sujeto: el mar y los acantilados sin el barco, el refugio vacío sin los hombres. En el video el fondo
se mueve lento y el sujeto rápido, como una toma real con profundidad. Así no se estiran los bordes ni se
ondulan las cuerdas, como pasa con el mapa de profundidad solo.

La máscara del sujeto combina el recorte automático (rembg) con lo que la IA borró (diferencia entre la
original y el fondo limpio, cerca del sujeto), para incluir fuego, faroles y detalles finos.

Si algo sale mal (no hay sujeto claro, la IA no lo borró, falta una librería), devuelve None y la escena
usa el método anterior: nunca corta la producción. Costo: una imagen del modelo chico por escena.
"""
import os

import cv2
import numpy as np
from PIL import Image

from . import imagenes

ACTIVAS = os.environ.get("PL_CAPAS", "0") == "1"  # apagadas por defecto: eran la mayor parte del gasto y de los defectos
ANCHO, ALTO = 1920, 1080
_sesion = None

PEDIDO = ("Remove the main foreground subject completely from this photo (people, ships, boats, animals or objects "
          "in front). Show only the empty background that was behind it, continuing the same landscape, "
          "architecture, light, weather and colors naturally. Keep the camera, framing and everything else "
          "identical. Photorealistic, no text.")


def _rembg(img: Image.Image) -> np.ndarray | None:
    global _sesion
    try:
        from rembg import new_session, remove
    except Exception as e:  # noqa: BLE001
        print(f"  capas desactivadas ({e})")
        return None
    if _sesion is None:
        _sesion = new_session("isnet-general-use")
    m = np.array(remove(img, session=_sesion, only_mask=True)).astype(np.float32) / 255
    return cv2.resize(m, (ANCHO, ALTO))


def _rellenar_huecos(m: np.ndarray) -> np.ndarray:
    inv = (1 - m).astype(np.uint8)
    k, lab, st, _ = cv2.connectedComponentsWithStats(inv)
    out = m.copy()
    for i in range(1, k):
        x, y, w, h, _a = st[i]
        if x > 0 and y > 0 and x + w < ANCHO and y + h < ALTO:  # no toca el borde: es un hueco
            out[lab == i] = 1
    return out


def mascara(original: np.ndarray, limpio: np.ndarray, rb: np.ndarray) -> np.ndarray:
    o = cv2.GaussianBlur(original.astype(np.float32), (0, 0), 3)
    c = cv2.GaussianBlur(limpio.astype(np.float32), (0, 0), 3)
    dif = np.abs(o - c).max(axis=2)
    cerca = cv2.dilate((rb > 0.3).astype(np.uint8), np.ones((61, 61), np.uint8))
    m = np.maximum((rb > 0.4).astype(np.uint8), ((dif > 45) & (cerca > 0)).astype(np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    k, lab, st, _ = cv2.connectedComponentsWithStats(m)
    limpia = np.zeros_like(m)
    for i in range(1, k):
        if st[i, 4] > ANCHO * ALTO * 0.002:
            limpia[lab == i] = 1
    limpia = _rellenar_huecos(limpia)
    limpia = cv2.dilate(limpia, np.ones((5, 5), np.uint8))
    return cv2.GaussianBlur(limpia.astype(np.float32), (0, 0), 1.8)


def revisar_capas(original, limpio, m, nombre: str = "") -> str | None:
    """Arma un cuadro con el sujeto corrido como en el video y le pide a la IA de visión que lo revise.
    Devuelve el problema si se nota el recorte (bordes negros, fantasmas, partes duplicadas, manchas o letras
    en el fondo), o None si se ve natural. Sin servicio de visión, solo quedan los controles automáticos."""
    # controles automáticos: máscara rota en muchos pedazos
    k, _, st, _ = cv2.connectedComponentsWithStats((m > 0.5).astype(np.uint8))
    grandes = sum(1 for i in range(1, k) if st[i, 4] > ANCHO * ALTO * 0.004)
    if grandes > 4:
        return f"el sujeto quedó partido en {grandes} pedazos"
    # cuadro de prueba: sujeto 3 % más grande y corrido, sobre el fondo limpio
    h, w = m.shape
    M = cv2.getRotationMatrix2D((w / 2, h / 2), 0, 1.03)
    M[0, 2] += w * 0.025
    suj = cv2.warpAffine(original, M, (w, h), borderMode=cv2.BORDER_REPLICATE)
    mm = cv2.warpAffine(m.astype(np.float32), M, (w, h))[..., None]
    prueba = (suj * mm + limpio * (1 - mm)).astype(np.uint8)
    ok, jpg = cv2.imencode(".jpg", cv2.resize(prueba, (1280, 720)), [cv2.IMWRITE_JPEG_QUALITY, 85])
    ok2, jpg2 = cv2.imencode(".jpg", cv2.resize(limpio, (1280, 720)), [cv2.IMWRITE_JPEG_QUALITY, 85])
    try:
        from . import ia
        r = ia.pedir("ojo", "You are a strict VFX supervisor. Return JSON only.",
                     "Image 1 is a 2.5D parallax test frame: the foreground subject was cut out and moved slightly "
                     "over an AI-generated clean background plate. Image 2 is that background plate alone. "
                     "Mark ok=false if a viewer would notice ANY of: black or dark borders/boxes around the subject, "
                     "halos, ghost or semi-transparent copies of people or objects, duplicated or cut body parts, "
                     "floating fragments, smeared blobs, garbled letters or shapes in the background plate, or a "
                     "background plate that still contains people. Return {\"ok\": true/false, \"problemas\": [\"...\"]}.",
                     imagenes=[jpg.tobytes(), jpg2.tobytes()], como_json=True,
                     tarea=f"capas {os.path.basename(nombre)}")
        if r.get("ok") is False:
            return "; ".join(r.get("problemas") or ["se nota el recorte"])[:160]
    except Exception:  # noqa: BLE001
        pass
    return None


def separar(img_jpg: str, origen: str = "", sin_red: bool = False) -> tuple[str | None, str | None]:
    """Devuelve (fondo_limpio.jpg, mascara.png) o (None, None) si la escena queda con el método anterior."""
    if not ACTIVAS:  # apagadas: ni siquiera se usan las guardadas
        return None, None
    fondo, masc = img_jpg.replace(".jpg", "_fondo.jpg"), img_jpg.replace(".jpg", "_mask.png")
    # marcas en .png para que queden en la caché junto con las imágenes
    marca, aprobada = img_jpg.replace(".jpg", "_capas_no.png"), img_jpg.replace(".jpg", "_capas_ok.png")
    if os.path.exists(marca) or os.path.exists(img_jpg.replace(".jpg", "_capas.no")):
        return None, None

    def descartar(motivo: str):
        print(f"  capas: {motivo}; queda el mapa de profundidad")
        Image.new("RGB", (1, 1)).save(marca)
        for f in (fondo, masc):
            if os.path.exists(f):
                os.remove(f)
        return None, None

    if os.path.exists(fondo) and os.path.exists(masc):
        if os.path.exists(aprobada) or sin_red:
            return fondo, masc
        # capas guardadas de antes de la prueba de movimiento: se revisan antes de usarlas
        original = cv2.resize(cv2.imread(img_jpg), (ANCHO, ALTO))
        limpio = cv2.resize(cv2.imread(fondo), (ANCHO, ALTO))
        m = cv2.resize(cv2.imread(masc, cv2.IMREAD_GRAYSCALE), (ANCHO, ALTO)).astype(np.float32) / 255
        problema = revisar_capas(original, limpio, m, img_jpg)
        if problema:
            return descartar(f"la prueba de movimiento salió mal ({problema})")
        Image.new("RGB", (1, 1)).save(aprobada)
        return fondo, masc
    if not ACTIVAS or sin_red or origen in ("reemplazo", "commons", "pexels", "cache-reemplazo"):
        return None, None

    img = Image.open(img_jpg).convert("RGB")
    rb = _rembg(img)
    if rb is None:
        return None, None
    cobertura = (rb > 0.4).mean()
    if not 0.03 < cobertura < 0.75:
        return descartar(f"sin sujeto claro (cobertura {cobertura:.2f})")
    try:
        nuevo = imagenes.klein(PEDIDO, 7, referencias=[img_jpg])
    except imagenes.CupoAgotado:
        return None, None
    if nuevo is None:
        return descartar(f"la IA no devolvió el fondo ({imagenes.ULTIMO_ERROR})")
    imagenes.GASTO["neuronas"] += imagenes.NEURONAS["flux2-klein"]
    imagenes.GASTO["capas"] = imagenes.GASTO.get("capas", 0) + 1
    original = cv2.resize(cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR), (ANCHO, ALTO))
    limpio = cv2.resize(cv2.cvtColor(np.array(nuevo.convert("RGB")), cv2.COLOR_RGB2BGR), (ANCHO, ALTO),
                        interpolation=cv2.INTER_LANCZOS4)
    # control: dentro del sujeto el fondo tiene que ser distinto (si no, la IA no lo borró)
    adentro = rb > 0.6
    dif = np.abs(original.astype(np.float32) - limpio.astype(np.float32)).max(axis=2)
    if adentro.any() and dif[adentro].mean() < 22:
        return descartar("la IA no borró el sujeto")
    m = mascara(original, limpio, rb)
    if m.mean() > 0.8:
        return descartar("máscara demasiado grande")
    problema = revisar_capas(original, limpio, m, img_jpg)
    if problema:
        return descartar(f"la prueba de movimiento salió mal ({problema})")
    cv2.imwrite(fondo, limpio, [cv2.IMWRITE_JPEG_QUALITY, 92])
    cv2.imwrite(masc, (m * 255).astype(np.uint8))
    Image.new("RGB", (1, 1)).save(aprobada)
    print(f"  capas: sujeto adelante y fondo limpio atrás ({m.mean():.0%} de la imagen)")
    return fondo, masc
