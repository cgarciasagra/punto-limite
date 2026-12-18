"""Genera unas pocas imágenes de muestra de un episodio con el modelo del video (FLUX.2 klein-4b)
para ver la calidad antes de producir. Usa unas 160 neuronas por imagen de la cuota gratis.

  python scripts/muestra_imagenes.py episodios/grafton/episodio.yaml g_tormenta g_cinco ... --salida muestra
"""
import argparse
import os
import sys

import yaml
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pl import imagenes  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("episodio")
    ap.add_argument("escenas", nargs="+")
    ap.add_argument("--salida", default="muestra")
    a = ap.parse_args()
    ep = yaml.safe_load(open(a.episodio, encoding="utf-8"))
    estilo = ep.get("estilo_imagen", "")
    por_id = {e["id"]: e for e in ep["escenas"]}
    os.makedirs(a.salida, exist_ok=True)
    hechas = []
    for i, eid in enumerate(a.escenas):
        e = por_id[eid]
        prompt = f"{e['imagen']['prompt']}, {estilo}"
        img = imagenes.klein(prompt, imagenes.semilla_fija(eid))
        if img is None:
            print(f"{eid}: sin imagen ({imagenes.ULTIMO_ERROR})")
            if imagenes.CUPO_AGOTADO["cloudflare"]:
                break
            continue
        print(f"{eid}: generada {img.size}")
        img = imagenes._ajustar(img)
        ruta = f"{a.salida}/{i + 1:02d}_{eid}.jpg"
        img.save(ruta, quality=92)
        hechas.append(ruta)
    if hechas:  # hoja de contacto
        W, H = 960, 540
        cols = 2
        filas = (len(hechas) + 1) // 2
        hoja = Image.new("RGB", (W * cols, H * filas))
        for k, r in enumerate(hechas):
            hoja.paste(Image.open(r).resize((W, H)), ((k % cols) * W, (k // cols) * H))
        hoja.save(f"{a.salida}/hoja_muestra.jpg", quality=88)
    print(f"{len(hechas)} imágenes de muestra; modelo {imagenes.MODELO_KLEIN}")
    if not hechas:
        sys.exit(1)


if __name__ == "__main__":
    main()
