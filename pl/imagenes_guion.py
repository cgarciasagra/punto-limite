"""Imágenes del guion aprobado, una por frase, para armar el video en otro editor.

Usa el mismo montaje con contexto que tenía el video automático (pl/montaje.py): el director ve la escena entera,
el glosario visual (quiénes son, cómo se visten, dónde pasa) y decide por frase si va una escena, un lugar u objeto,
una foto real del dueño o un cuadro de datos; cada imagen pasa el control visual y el lector de letras.

Salida: entrega/001.jpg, 002.jpg… numeradas igual que las líneas de guion_para_narrar.txt (una frase por línea,
sin contar los renglones en blanco), y entrega/LISTA.txt con número, tipo, rótulo sugerido y frase.

Uso: python -m pl.imagenes_guion episodios/<caso>/episodio.yaml --salida salida
"""
from __future__ import annotations

import argparse
import json
import os
import shutil

import yaml
from PIL import Image, ImageEnhance, ImageFilter

from . import cuadros, etapas, guionista, imagenes, montaje
from .producir import _imagen_documental, foto_propia


NOMBRES = {"ESCENA": "escenas", "OBJETO_ENTORNO": "lugares u objetos", "ARCHIVO": "fotos tuyas",
           "MAPA_DATO": "cuadros de datos"}
ANCHO, ALTO = 1920, 1080
FONDO = (13, 14, 16)


def a_la_derecha(ruta: str, tipo: str) -> Image.Image:
    """El conductor aparece a la izquierda: lo importante va en la mitad derecha.
    - Foto real: la foto entera a la derecha y, detrás, la misma foto ampliada, desenfocada y oscurecida.
    - Cuadro de datos: el cuadro achicado a la derecha sobre el fondo oscuro del canal.
    - Imagen generada: ya viene compuesta así (se pide y lo exige el control); queda igual."""
    img = Image.open(ruta).convert("RGB")
    if tipo not in ("ARCHIVO", "MAPA_DATO"):
        return img.resize((ANCHO, ALTO))
    if tipo == "ARCHIVO":
        esc = max(ANCHO / img.width, ALTO / img.height)
        fondo = img.resize((int(img.width * esc) + 1, int(img.height * esc) + 1)).crop((0, 0, ANCHO, ALTO))
        fondo = ImageEnhance.Brightness(fondo.filter(ImageFilter.GaussianBlur(28))).enhance(0.45)
        caja = (int(ANCHO * 0.62), int(ALTO * 0.88))
    else:
        fondo = Image.new("RGB", (ANCHO, ALTO), FONDO)
        caja = (int(ANCHO * 0.70), int(ALTO * 0.70))
    e = min(caja[0] / img.width, caja[1] / img.height)
    chica = img.resize((int(img.width * e), int(img.height * e)), Image.LANCZOS)
    x = ANCHO - chica.width - int(ANCHO * 0.035)
    fondo.paste(chica, (x, (ALTO - chica.height) // 2))
    return fondo


def generar(ruta: str, salida: str, usar_ia: bool = True, sin_red: bool = False) -> dict:
    ep = yaml.safe_load(open(ruta, encoding="utf-8"))
    ep["_carpeta"] = os.path.dirname(ruta)
    ep["_lado_libre"] = ep.get("lado_libre", "izquierda")  # el conductor narra desde la izquierda
    trabajo, entrega = os.path.join(salida, "trabajo"), os.path.join(salida, "entrega")
    os.makedirs(trabajo, exist_ok=True)
    shutil.rmtree(entrega, ignore_errors=True)
    os.makedirs(entrega)
    glos = etapas.glosario_visual(ep, salida, usar_ia and not sin_red)
    print(f"  glosario visual: {len(glos)} términos", flush=True)
    controles, lista, n, tipos = {}, [], 0, {}
    for i, e in enumerate(ep["escenas"]):
        frases = guionista.oraciones(e.get("voz", ""))
        if not frases:
            continue
        propia = foto_propia(ep, e["id"])
        plan = montaje.planificar_escena(e, ep, frases, salida, usar_ia and not sin_red, bool(propia))
        print(f"[{i + 1}/{len(ep['escenas'])}] {e['id']}: " + " · ".join(p["tipo"] for p in plan), flush=True)
        for k, (frase, toma) in enumerate(zip(frases, plan)):
            n += 1
            id_k = f"{e['id']}_f{k}"
            img = os.path.join(trabajo, f"{e['id']}_f{k}.jpg")  # por id de escena: sobrevive a cambios de orden
            tipo = toma["tipo"]
            if tipo == "ARCHIVO":
                imagenes.ajustar_foto(propia, img)
            elif not (tipo in montaje.GENERADAS and _imagen_documental(toma, ep, img, id_k, i * 100 + k, sin_red,
                                                                       usar_ia, controles)):
                if tipo != "MAPA_DATO":
                    motivo = "; ".join(str(x) for x in ((controles.get(id_k) or {}).get("problemas") or [])[:2])
                    print(f"  {n:03d}: no pasó el control; va un cuadro ({motivo[:180]})", flush=True)
                    tipo = "MAPA_DATO"
                cuadros.dibujar(toma["cuadro"], img, salida, sin_red)
            tipos[tipo] = tipos.get(tipo, 0) + 1
            a_la_derecha(img, tipo).save(os.path.join(entrega, f"{n:03d}.jpg"), quality=84)
            extra = f" | rótulo: {toma['rotulo']}" if toma.get("rotulo") else ""
            extra += f" | cartel: {toma['texto']}" if toma.get("texto") else ""
            lista.append(f"{n:03d} | {tipo}{extra} | {frase}")
    nombres = NOMBRES
    cabecera = [f"Imágenes de «{ep.get('titulo', '')}»: una por frase, en el orden de guion_para_narrar.txt.",
                "Tipos: " + ", ".join(f"{v} {nombres.get(t, t)}" for t, v in tipos.items()) + ".",
                "Los rótulos sugeridos (fechas, lugares, nombres) se escriben en tu editor: las imágenes no traen texto.",
                "Lo importante de cada imagen está a la derecha: el lado izquierdo queda libre para vos.",
                ""]
    open(os.path.join(entrega, "LISTA.txt"), "w", encoding="utf-8").write("\n".join(cabecera + lista) + "\n")
    resumen = {"imagenes": n, "tipos": tipos, "titulo": ep.get("titulo", ""),
               "rechazadas": sum(1 for c in controles.values() if c.get("ok") is False)}
    json.dump(resumen, open(os.path.join(salida, "resumen.json"), "w"), ensure_ascii=False)
    print(json.dumps(resumen, ensure_ascii=False))
    return resumen


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("episodio")
    ap.add_argument("--salida", default="salida")
    ap.add_argument("--sin-red", action="store_true")
    a = ap.parse_args()
    try:
        generar(a.episodio, a.salida, usar_ia=not a.sin_red, sin_red=a.sin_red)
    except imagenes.CupoAgotado as e:
        print(f"CUPO: {e}")
        open(os.path.join(a.salida, "CUPO_AGOTADO"), "w").write(str(e))
        raise SystemExit(3)


if __name__ == "__main__":
    main()
