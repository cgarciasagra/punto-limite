"""Versión final de una portada aprobada, con el mejor modelo de imágenes (FLUX.2 dev).

Los bocetos salen con el modelo económico. Cuando respondés `portada 2` (o `portada 1 y 3`), se rehace el
fondo de esa portada con flux-2-dev en 2 opciones, con el mismo texto y el mismo diseño, y se elige la que
el control visual puntúa mejor (te llegan las dos igual). Costo aproximado: US$0,06 por opción.

  python -m pl.portada_final portadas.json 2 --salida finales
"""
import argparse
import json
import os
import sys

from PIL import Image

from . import etapas, imagenes, paquete

PASOS = int(os.environ.get("PL_PASOS_PORTADA", "25"))
OPCIONES = int(os.environ.get("PL_OPCIONES_PORTADA", "2"))


def fondo_final(prompt: str, semilla: int) -> Image.Image | None:
    texto = (prompt + ", cinematic still from a historical documentary film, dramatic natural light, "
             "subject in the right half, left half dark and empty for text, muted desaturated colors, "
             "photorealistic, highly detailed, no text, no watermark, no gore")
    img = imagenes.klein(texto, semilla, ancho=1536, alto=864, modelo=imagenes.MODELO_PORTADA,
                         extra={"steps": PASOS})
    if img is None:  # si el modelo no acepta los pasos, sin ellos
        img = imagenes.klein(texto, semilla, ancho=1536, alto=864, modelo=imagenes.MODELO_PORTADA)
    return img


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ideas")
    ap.add_argument("numeros", nargs="+", type=int)
    ap.add_argument("--salida", default="finales")
    a = ap.parse_args()
    datos = json.load(open(a.ideas, encoding="utf-8"))
    os.makedirs(a.salida, exist_ok=True)
    hechas = []
    for n in a.numeros:
        idea = datos["portadas"][n - 1]
        notas = []
        for k in range(OPCIONES):
            img = fondo_final(idea["prompt"], imagenes.semilla_fija(f"final{n}{k}{idea['prompt']}"))
            if img is None:
                print(f"portada {n} opción {k + 1}: sin imagen ({imagenes.ULTIMO_ERROR})")
                continue
            ruta = f"{a.salida}/portada_{n}_final_{'ab'[k]}.jpg"
            paquete.portada(imagenes._ajustar(img), idea["texto"], idea.get("acento", "rojo"), ruta)
            nota = etapas.ojo(ruta, {"id": f"portada_{n}", "voz": idea["texto"],
                                     "imagen": {"prompt": idea["prompt"]}})
            notas.append((nota.get("puntaje") or 0, ruta))
            hechas.append(ruta)
            print(f"portada {n} opción {'AB'[k]}: {nota.get('puntaje')}/10")
        if notas:
            mejor = max(notas)[1]
            Image.open(mejor).save(f"{a.salida}/portada_{n}_final.jpg", quality=92)
    if not hechas:
        sys.exit(1)


if __name__ == "__main__":
    main()
