"""Comparación del efecto 2.5D: método actual (mapa de profundidad) vs. capas reales con fondo limpio
generado por IA (edición con FLUX.2 klein). Saca un MP4 lado a lado por escena.

  python scripts/demo_capas.py imagen.jpg nombre "lo que hay que borrar (en inglés)" --salida demo
"""
import argparse
import os
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pl import imagenes, profundidad  # noqa: E402

W, H, FPS, SEG = 1280, 720, 30, 5
MARGEN = 1.10  # se trabaja más grande y se recorta el centro para no ver bordes


def fondo_limpio(img_jpg: str, que: str, destino: str) -> np.ndarray | None:
    prompt = (f"Remove {que} completely from this photo. Show only the empty background that was behind it, "
              "continuing the same landscape, light, weather and colors naturally. Keep everything else identical. "
              "Photorealistic, no text.")
    im = imagenes.klein(prompt, 7, referencias=[img_jpg], ancho=1536, alto=864)
    if im is None:
        print("sin fondo limpio:", imagenes.ULTIMO_ERROR)
        return None
    im.convert("RGB").resize((1920, 1080), Image.LANCZOS).save(destino, quality=94)
    return cv2.imread(destino)


def mascara(img_jpg: str) -> np.ndarray:
    from rembg import new_session, remove
    a = np.array(remove(Image.open(img_jpg).convert("RGB"), session=new_session("isnet-general-use"),
                        only_mask=True)).astype(np.float32) / 255
    a = cv2.resize(a, (1920, 1080))
    return cv2.GaussianBlur(a, (0, 0), 1.5)


def camara(t: float) -> tuple[float, float]:
    """Paneo suave de izquierda a derecha con un leve acercamiento."""
    k = 0.5 - 0.5 * np.cos(np.pi * t)
    return (k - 0.5) * 2, 1.0 + 0.04 * k


def transformar(img: np.ndarray, dx: float, zoom: float) -> np.ndarray:
    h, w = img.shape[:2]
    M = np.float32([[zoom, 0, (1 - zoom) * w / 2 + dx], [0, zoom, (1 - zoom) * h / 2]])
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def recortar(f: np.ndarray) -> np.ndarray:
    h, w = f.shape[:2]
    cw, ch = int(w / MARGEN), int(h / MARGEN)
    x, y = (w - cw) // 2, (h - ch) // 2
    return cv2.resize(f[y:y + ch, x:x + cw], (W, H), interpolation=cv2.INTER_AREA)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("imagen")
    ap.add_argument("nombre")
    ap.add_argument("que")
    ap.add_argument("--salida", default="demo")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    base = cv2.resize(cv2.imread(a.imagen), (1920, 1080))
    cv2.imwrite(f"{a.salida}/{a.nombre}_original.jpg", base)
    prof = cv2.imread(profundidad.mapa(a.imagen, f"{a.salida}/{a.nombre}_prof.png"), 0)
    prof = (cv2.resize(prof, (1920, 1080)).astype(np.float32) / 255).astype(np.float32)
    print("fondo limpio: pidiendo a klein")
    limpio = fondo_limpio(f"{a.salida}/{a.nombre}_original.jpg", a.que, f"{a.salida}/{a.nombre}_fondo_limpio.jpg")
    alfa = mascara(f"{a.salida}/{a.nombre}_original.jpg")
    alfa3 = alfa[..., None]
    xs, ys = np.meshgrid(np.arange(1920, dtype=np.float32), np.arange(1080, dtype=np.float32))
    amp = 1920 * 0.035  # cuánto se mueve el primer plano
    cuadros = f"{a.salida}/{a.nombre}_cuadros"
    os.makedirs(cuadros, exist_ok=True)
    n = FPS * SEG
    for i in range(n):
        p, zoom = camara(i / (n - 1))
        # A) método actual: cada píxel se corre según su profundidad (se estira en los bordes del sujeto)
        mx = (xs - p * amp * (0.25 + 0.75 * prof)).astype(np.float32)
        A = cv2.remap(base, mx, ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        A = transformar(A, 0, zoom)
        # B) capas reales: fondo limpio lento + sujeto recortado rápido
        if limpio is not None:
            fondo = transformar(limpio, -p * amp * 0.25, zoom)
            frente = transformar(base, -p * amp, zoom * 1.01)
            af = transformar((alfa3 * 255).astype(np.uint8), -p * amp, zoom * 1.01)
            af = (af.astype(np.float32) / 255)[..., None] if af.ndim == 2 else af.astype(np.float32)[..., :1] / 255
            B = (frente * af + fondo * (1 - af)).astype(np.uint8)
        else:
            B = A
        izq, der = recortar(A), recortar(B)
        lado = np.zeros((H // 2 + 50, W, 3), np.uint8)
        par = np.hstack([cv2.resize(izq, (W // 2, H // 2)), cv2.resize(der, (W // 2, H // 2))])
        lado[50:] = par
        cv2.putText(lado, "ACTUAL (mapa de profundidad)", (20, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (218, 228, 233), 2, cv2.LINE_AA)
        cv2.putText(lado, "NUEVO (capas con fondo limpio)", (W // 2 + 20, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (218, 228, 233), 2, cv2.LINE_AA)
        cv2.imwrite(f"{cuadros}/l{i:04d}.jpg", lado, [cv2.IMWRITE_JPEG_QUALITY, 92])
        cv2.imwrite(f"{cuadros}/a{i:04d}.jpg", izq, [cv2.IMWRITE_JPEG_QUALITY, 92])
        cv2.imwrite(f"{cuadros}/b{i:04d}.jpg", der, [cv2.IMWRITE_JPEG_QUALITY, 92])
    for pref, nombre in (("l", "comparacion"), ("a", "actual"), ("b", "nuevo")):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", f"{cuadros}/{pref}%04d.jpg",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                        f"{a.salida}/{a.nombre}_{nombre}.mp4"], check=True)
    print("listo", a.nombre, "fondo limpio:", limpio is not None)


if __name__ == "__main__":
    main()
