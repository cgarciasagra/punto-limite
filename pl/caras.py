"""Misma cara de principio a fin.

Compara la cara de cada personaje en una imagen con su retrato de referencia usando un modelo de
reconocimiento facial (OpenCV SFace + detector YuNet, gratis y en la máquina, sin servicios externos).
Si la cara de la escena no es la misma persona que la del retrato, la imagen se rechaza y se hace otra.
"""
from __future__ import annotations

import os

import cv2
import numpy as np
import requests

MODELOS = {
    "detector": ("face_detection_yunet_2023mar.onnx",
                 "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/"
                 "face_detection_yunet_2023mar.onnx"),
    "reconocedor": ("face_recognition_sface_2021dec.onnx",
                    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
                    "face_recognition_sface/face_recognition_sface_2021dec.onnx"),
}
CARPETA = os.environ.get("PL_MODELOS_CARAS", os.path.expanduser("~/.cache/punto-limite/caras"))
MISMA_PERSONA = 0.36  # similitud coseno de SFace: por encima, es la misma persona (umbral del modelo: 0.363)
_cache = {}


def _modelo(nombre: str) -> str | None:
    archivo, url = MODELOS[nombre]
    ruta = os.path.join(CARPETA, archivo)
    if not os.path.exists(ruta):
        try:
            os.makedirs(CARPETA, exist_ok=True)
            r = requests.get(url, timeout=120)
            r.raise_for_status()
            open(ruta, "wb").write(r.content)
        except Exception as e:  # noqa: BLE001
            print(f"  caras: no pude bajar el modelo {archivo} ({e}); sigo sin este control")
            return None
    return ruta


def _herramientas():
    if "h" not in _cache:
        det, rec = _modelo("detector"), _modelo("reconocedor")
        _cache["h"] = (cv2.FaceDetectorYN.create(det, "", (320, 320), 0.8, 0.3, 5000),
                       cv2.FaceRecognizerSF.create(rec, "")) if det and rec else None
    return _cache["h"]


def rostros(ruta: str) -> list[np.ndarray]:
    """Huella de cada cara de la imagen (las caras muy chicas no se cuentan: no se pueden comparar)."""
    h = _herramientas()
    img = cv2.imread(ruta)
    if h is None or img is None:
        return []
    det, rec = h
    esc = 1280 / max(img.shape[:2])
    if esc < 1:
        img = cv2.resize(img, None, fx=esc, fy=esc)
    det.setInputSize((img.shape[1], img.shape[0]))
    _, caras = det.detect(img)
    huellas = []
    for c in (caras if caras is not None else []):
        if min(c[2], c[3]) < 48:
            continue
        huellas.append(rec.feature(rec.alignCrop(img, c)).copy())
    return huellas


def parecido(a: np.ndarray, b: np.ndarray) -> float:
    return float(_herramientas()[1].match(a, b, cv2.FaceRecognizerSF_FR_COSINE))


MINIMO = 0.40   # parecido mínimo con su propio retrato
MARGEN = 0.05   # y más parecido a su retrato que al de cualquier otro personaje
_huellas_ref = {}


def _huella_retrato(ruta: str):
    if ruta not in _huellas_ref:
        r = rostros(ruta) if ruta and os.path.exists(ruta) else []
        _huellas_ref[ruta] = r[0] if len(r) == 1 else None  # un retrato de grupo no sirve para comparar caras
    return _huellas_ref[ruta]


def revisar(imagen: str, esperados: list[str], retratos: dict[str, str]) -> str | None:
    """esperados: personajes que tienen que aparecer; retratos: {personaje: retrato} de TODO el episodio.
    Las caras generadas por IA se parecen mucho entre sí, así que no alcanza con un umbral fijo: cada personaje
    esperado tiene que tener en la imagen una cara que se parezca más a SU retrato que al de los demás.
    Devuelve el problema, o None si está bien o no se puede saber (sin caras visibles, de espaldas, lejos)."""
    if _herramientas() is None:
        return None
    huellas = {p: h for p, r in retratos.items() if (h := _huella_retrato(r)) is not None}
    esperados = [p for p in esperados if p in huellas]
    if not esperados:
        return None
    caras = rostros(imagen)
    if not caras:
        return None
    problemas = []
    for p in esperados:
        mejor, sim = None, -1.0
        for c in caras:
            v = parecido(c, huellas[p])
            if v > sim:
                mejor, sim = c, v
        otros = max((parecido(mejor, h) for q, h in huellas.items() if q != p), default=-1.0)
        if sim < MINIMO or sim < otros + MARGEN:
            problemas.append(f"{p} no tiene la misma cara que en su retrato (parecido {sim:.2f}, con otro {otros:.2f})")
        if len(caras) == 1:  # una sola cara visible: es la del primero que debería estar
            break
    return "; ".join(problemas) or None
