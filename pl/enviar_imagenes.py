"""Comprime las imágenes del guion en zips de hasta ~17 MB (Gmail admite 25 MB por mail, y el adjunto pesa un
tercio más al viajar) y los manda por mail, uno por mail. Devuelve el texto para el aviso.

Uso: python -m pl.enviar_imagenes salida --link <url del zip completo>
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import zipfile

from . import correo
from .imagenes_guion import NOMBRES

LIMITE = 17 * 1024 * 1024


def partir(entrega: str, destino: str, base: str) -> list[str]:
    fotos = sorted(glob.glob(os.path.join(entrega, "[0-9][0-9][0-9].jpg")))
    grupos, actual, peso = [], [], 0
    for f in fotos:
        t = os.path.getsize(f)
        if actual and peso + t > LIMITE:
            grupos.append(actual)
            actual, peso = [], 0
        actual.append(f)
        peso += t
    if actual:
        grupos.append(actual)
    zips = []
    for k, g in enumerate(grupos, start=1):
        nombre = os.path.join(destino, f"{base}_imagenes_{os.path.basename(g[0])[:3]}-{os.path.basename(g[-1])[:3]}.zip")
        with zipfile.ZipFile(nombre, "w", zipfile.ZIP_STORED) as z:  # las JPG ya vienen comprimidas
            for f in g:
                z.write(f, os.path.basename(f))
            if k == 1:
                z.write(os.path.join(entrega, "LISTA.txt"), "LISTA.txt")
        zips.append(nombre)
    return zips


def completo(entrega: str, destino: str) -> str:
    nombre = os.path.join(destino, "imagenes.zip")
    with zipfile.ZipFile(nombre, "w", zipfile.ZIP_STORED) as z:
        for f in sorted(glob.glob(os.path.join(entrega, "*"))):
            z.write(f, os.path.basename(f))
    return nombre


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("salida")
    ap.add_argument("--base", default="guion")
    ap.add_argument("--link", default="")
    a = ap.parse_args()
    entrega = os.path.join(a.salida, "entrega")
    res = json.load(open(os.path.join(a.salida, "resumen.json")))
    zips = partir(entrega, a.salida, a.base)
    enviados, error = 0, ""
    for k, z in enumerate(zips, start=1):
        cuerpo = (f"Imágenes de «{res['titulo']}»: {res['imagenes']} en total, una por frase, numeradas igual que "
                  f"las líneas del guion (001 = primera frase). Lo importante está a la derecha: el lado izquierdo "
                  f"queda libre para vos.\n\nParte {k} de {len(zips)}: "
                  f"{os.path.basename(z)}." + ("\nEn esta parte va LISTA.txt con la frase y el rótulo sugerido de "
                                                "cada imagen." if k == 1 else "")
                  + (f"\n\nTodas juntas en un solo archivo: {a.link}" if a.link else "") + "\n\n— Punto Límite")
        try:
            correo.enviar_archivos(f"Imágenes: {res['titulo']} ({k}/{len(zips)})", cuerpo, [z])
            enviados += 1
        except RuntimeError as e:
            error = str(e)
            break
    tipos = ", ".join(f"{v} {NOMBRES.get(t, t)}" for t, v in res["tipos"].items())
    texto = (f"🖼️ **{res['imagenes']} imágenes listas**, una por frase y numeradas como las líneas del guion "
             f"({tipos}).\n\n")
    texto += (f"Te las mandé por mail en {len(zips)} parte{'s' if len(zips) > 1 else ''} (Gmail no deja más de "
              "25 MB por mail)." if enviados == len(zips) else
              f"⚠️ Mandé {enviados} de {len(zips)} partes por mail: {error}.")
    if a.link:
        texto += f"\n\n📦 **Todas juntas:** {a.link}"
    open(os.path.join(a.salida, "aviso_imagenes.md"), "w", encoding="utf-8").write(texto)
    print(texto)


if __name__ == "__main__":
    main()
