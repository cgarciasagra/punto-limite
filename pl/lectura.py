"""Lectura de texto en imágenes generadas, sin IA (OCR con Tesseract).

El modelo de imágenes escribe carteles aunque se le prohíba ("POLCÍJA", "BANCO RIÓ"). El control visual con IA
no los ve todos, así que esta segunda red busca, con OCR, las palabras que el modelo suele escribir (instituciones,
carteles) . Probado con las 258 imágenes de `prueba-19`: atrapa la mitad de las
imágenes con letras y no dio ningún falso positivo. Si Tesseract no está instalado, no bloquea nada.
"""
from __future__ import annotations

import difflib
import re
import unicodedata

VOCABULARIO = ("POLICIA POLICE BANCO BANK RIO FEDERAL ARGENTINA JOYERIA CARCEL PRISION TRIBUNAL JUZGADO FISCALIA "
               "ESCUELA GENDARMERIA COMPRAMOS SUCURSAL SALIDA PELIGRO HOSPITAL ESTACION").split()


def _n(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.upper()) if unicodedata.category(c) != "Mn")


def palabras_visibles(ruta: str, extra: list[str] | None = None) -> list[str]:
    """Palabras de cartel que el OCR encuentra en la imagen ([] si no hay o si no hay OCR)."""
    try:
        import pytesseract
        from PIL import Image, ImageOps
    except ImportError:
        return []
    voc = [_n(v) for v in VOCABULARIO + [w for w in (extra or []) if len(w) >= 4]]
    try:
        im = Image.open(ruta).convert("L")
        vistas = (im, ImageOps.autocontrast(im.resize((im.width * 2, im.height * 2))),
                  ImageOps.invert(ImageOps.autocontrast(im)))
        tokens = set()
        for v in vistas:
            d = pytesseract.image_to_data(v, lang="spa+eng", config="--psm 11",
                                          output_type=pytesseract.Output.DICT)
            for w, c in zip(d["text"], d["conf"]):
                t = _n(re.sub(r"[^A-Za-zÁÉÍÓÚÑáéíóúñ]", "", w))
                if float(c) >= 35 and len(t) >= 4:
                    tokens.add(t)
    except Exception:  # OCR roto o sin idiomas: no frena la producción
        return []
    return sorted({t for t in tokens for v in voc
                   if difflib.SequenceMatcher(None, t, v).ratio() >= 0.75 or (v.startswith(t[:5]) and len(t) <= len(v) + 1)})
