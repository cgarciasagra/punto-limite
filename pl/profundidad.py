"""Mapa de profundidad de cada imagen, para el efecto 2.5D.

Con el mapa (blanco = cerca, negro = lejos) el render mueve cada píxel según su
distancia a la cámara: el primer plano se desplaza más que el fondo, como en un
documental filmado con dolly. Así una imagen fija parece una toma real.

1. Depth Anything V2 (modelo abierto, ONNX) si está descargado. En GitHub Actions
   el workflow lo baja una vez y lo guarda en caché.
2. Si no está, una estimación propia: horizonte en degradé + el sujeto recortado
   con rembg (si está instalado) traído al frente.
Siempre devuelve un mapa: nunca corta la producción.
"""
import os

import cv2
import numpy as np

MODELO = os.environ.get("PL_MODELO_PROFUNDIDAD", os.path.expanduser("~/.cache/punto-limite/depth_anything_v2_small.onnx"))
ANCHO, ALTO = 960, 540
_sesion = None


def _modelo(img_rgb: np.ndarray) -> np.ndarray | None:
    global _sesion
    if not os.path.exists(MODELO):
        return None
    try:
        import onnxruntime as ort
        if _sesion is None:
            _sesion = ort.InferenceSession(MODELO, providers=["CPUExecutionProvider"])
        x = cv2.resize(img_rgb, (518, 518), interpolation=cv2.INTER_CUBIC).astype(np.float32) / 255.0
        x = (x - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
        x = x.transpose(2, 0, 1)[None].astype(np.float32)
        salida = _sesion.run(None, {_sesion.get_inputs()[0].name: x})[0]
        d = np.squeeze(salida).astype(np.float32)  # profundidad inversa relativa: alto = cerca
        return d
    except Exception as e:  # noqa: BLE001
        print(f"  profundidad: modelo no disponible ({e}); uso estimación")
        return None


def _estimacion(img_rgb: np.ndarray) -> np.ndarray:
    h, w = img_rgb.shape[:2]
    # Abajo cerca, arriba lejos, con una curva suave hacia el horizonte.
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    d = np.clip((y - 0.35) / 0.65, 0, 1) ** 1.3 * 0.75 * np.ones((1, w), np.float32)
    # Lo que tiene más detalle tiende a estar más cerca (bordes nítidos vs. niebla).
    gris = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2GRAY)
    detalle = cv2.GaussianBlur(np.abs(cv2.Laplacian(gris, cv2.CV_32F)), (0, 0), 25)
    detalle /= detalle.max() + 1e-6
    d = d * 0.75 + detalle * 0.25
    try:
        from PIL import Image
        from rembg import new_session, remove
        alfa = np.array(remove(Image.fromarray(img_rgb), session=new_session("isnet-general-use"),
                               only_mask=True)).astype(np.float32) / 255
        if 0.03 < (alfa > 0.5).mean() < 0.7:
            d = np.maximum(d, cv2.GaussianBlur(alfa, (0, 0), 6) * 0.95)
    except Exception:  # noqa: BLE001
        pass
    return d


def mapa(origen_jpg: str, destino_png: str) -> str:
    if os.path.exists(destino_png):
        return destino_png
    img = cv2.cvtColor(cv2.imread(origen_jpg), cv2.COLOR_BGR2RGB)
    d = _modelo(img)
    fuente = "modelo"
    if d is None:
        d, fuente = _estimacion(img), "estimación"
    d = cv2.resize(d, (ANCHO, ALTO), interpolation=cv2.INTER_CUBIC)
    lo, hi = np.percentile(d, 2), np.percentile(d, 98)
    d = np.clip((d - lo) / (hi - lo + 1e-6), 0, 1)
    # Agranda un poco lo cercano para que los bordes del sujeto no se desgarren al moverse.
    d = cv2.dilate(d, np.ones((7, 7), np.uint8))
    d = cv2.GaussianBlur(d, (0, 0), 2.2)
    cv2.imwrite(destino_png, (d * 255).astype(np.uint8))
    print(f"  profundidad: {fuente}")
    return destino_png
