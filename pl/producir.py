"""Produce un video a partir de un episodio en YAML.

Uso:
  python -m pl.producir episodios/grafton/gancho.yaml --salida salida/grafton
  (agregar --sin-red para probar sin internet: imágenes de reemplazo y voz muda)
"""
import argparse
import json
import os
import subprocess
import sys
import time

import yaml

from . import audio, capas, imagenes, voz

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ESCENA_HTML = os.path.join(RAIZ, "pl", "render", "escena.html")
LOGO = os.path.join(RAIZ, "assets", "brand", "PuntoLimite_logo.png")
ATM_AUDIO = {"lluvia": "lluvia", "niebla": "niebla", "brasas": "brasas", "ninguna": "ninguna"}


def armar_linea_de_tiempo(ep: dict, dir_sal: str, sin_red: bool, voz_nombre: str) -> dict:
    escenas, voces, ambientes, golpes, roces, tics = [], [], [], [], [], []
    t = 0.6
    for i, e in enumerate(ep["escenas"]):
        print(f"[{i + 1}/{len(ep['escenas'])}] {e['id']}")
        img = os.path.join(dir_sal, f"{i:02d}_{e['id']}.jpg")
        print("  imagen:", imagenes.conseguir(e, ep.get("estilo_imagen", ""), img, semilla=i, sin_red=sin_red))
        pp = fondo = None
        if e.get("capas"):
            r = capas.separar(img, dir_sal, f"{i:02d}_{e['id']}")
            if r:
                pp, fondo = r
        n = voz.narrar(e["voz"], os.path.join(dir_sal, f"{i:02d}_{e['id']}_voz"), voz=voz_nombre, sin_red=sin_red)
        ini = t
        t_voz = ini + 0.25
        fin = t_voz + n["duracion"] + 0.55
        if i == len(ep["escenas"]) - 1:
            fin += 2.2
        voces.append((n["wav"], t_voz))

        def momento(clave, defecto=0.0):
            w = voz.cuando_dice(n["palabras"], clave) if clave else None
            return t_voz + (w if w is not None else defecto) - 0.05

        ags = []
        for a in e.get("agregados", []):
            a = dict(a)
            if a.get("al_fin"):
                a["t"] = t_voz + n["duracion"] + 0.3
            elif isinstance(a.get("al_decir"), list):
                a["ts"] = [momento(k, j * 0.8) for j, k in enumerate(a["al_decir"])]
                a["t"] = a["ts"][0]
            else:
                a["t"] = momento(a.get("al_decir"))
            if a["tipo"] == "contador" and a["de"] != a["a"]:
                pasos = abs(a["de"] - a["a"])
                tics += [a["t"] + 0.35 + 1.3 * k / pasos for k in range(1, pasos + 1)]
            ags.append(a)

        atm = e.get("atmosfera", "ninguna")
        sonidos = e.get("sonido") or []
        ambientes.append(("tormenta" if "tormenta" in sonidos else ATM_AUDIO.get(atm, "ninguna"), ini, fin))
        for s in sonidos:
            if s.startswith("golpe@"):
                golpes.append(momento(s.split("@", 1)[1]))
        if i > 0:
            roces.append(ini)

        escenas.append({"id": e["id"], "ini": ini, "fin": fin, "mov": e.get("movimiento", "zoom_in"),
                        "atm": atm, "img": "file://" + os.path.abspath(img),
                        "pp": "file://" + os.path.abspath(pp) if pp else None,
                        "fondo": "file://" + os.path.abspath(fondo) if fondo else None,
                        "agregados": ags})
        t = fin
    dur = t + 0.4
    return {"duracion": dur, "escenas": escenas, "logo": "file://" + LOGO,
            "_audio": {"voces": voces, "ambientes": ambientes, "golpes": golpes, "roces": roces, "tics": tics}}


def filmar(tl: dict, salida_mp4: str, fps: int = 30) -> None:
    from playwright.sync_api import sync_playwright
    tl_js = {k: v for k, v in tl.items() if not k.startswith("_")}
    tmp = salida_mp4.replace(".mp4", "_tmp.mp4")
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps),
                           "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                           "-pix_fmt", "yuv420p", "-r", str(fps), tmp], stdin=subprocess.PIPE)
    with sync_playwright() as p:
        nav = p.chromium.launch(executable_path=os.environ.get("PL_CHROME") or None, args=["--allow-file-access-from-files", "--force-device-scale-factor=1"])
        pag = nav.new_page(viewport={"width": 1920, "height": 1080})
        pag.add_init_script("window.TL = " + json.dumps(tl_js) + ";")
        pag.goto("file://" + ESCENA_HTML)
        pag.wait_for_function("window.listo === true")
        pag.wait_for_timeout(800)
        total = int(tl["duracion"] * fps)
        t0 = time.time()
        for i in range(total):
            pag.evaluate(f"render({i / fps})")
            ff.stdin.write(pag.screenshot(type="jpeg", quality=92))
            if i % 150 == 0:
                print(f"  cuadro {i}/{total} ({time.time() - t0:.0f}s)")
        nav.close()
    ff.stdin.close()
    if ff.wait() != 0:
        sys.exit("ffmpeg falló al codificar el video")
    os.replace(tmp, salida_mp4)


def cuadros_de_control(tl: dict, dir_sal: str, momentos: list) -> None:
    from playwright.sync_api import sync_playwright
    tl_js = {k: v for k, v in tl.items() if not k.startswith("_")}
    with sync_playwright() as p:
        nav = p.chromium.launch(executable_path=os.environ.get("PL_CHROME") or None, args=["--allow-file-access-from-files"])
        pag = nav.new_page(viewport={"width": 1920, "height": 1080})
        pag.add_init_script("window.TL = " + json.dumps(tl_js) + ";")
        pag.goto("file://" + ESCENA_HTML)
        pag.wait_for_function("window.listo === true")
        pag.wait_for_timeout(800)
        for m in momentos:
            pag.evaluate(f"render({m})")
            pag.screenshot(path=os.path.join(dir_sal, f"control_{m:05.1f}.jpg"), type="jpeg", quality=85)
        nav.close()


def muestras_de_voz(ep: dict, dir_sal: str) -> None:
    texto = " ".join(e["voz"] for e in ep["escenas"])
    os.makedirs(os.path.join(dir_sal, "voces"), exist_ok=True)
    for v in voz.VOCES_MUESTRA:
        try:
            voz.narrar(texto, os.path.join(dir_sal, "voces", v))
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", os.path.join(dir_sal, "voces", v + ".wav"),
                            "-b:a", "128k", os.path.join(dir_sal, f"voz_{v}.mp3")], check=True)
        except Exception as e:  # noqa: BLE001
            print(f"  muestra {v} falló: {e}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("episodio")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--sin-red", action="store_true")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--voz", default=os.environ.get("PL_VOZ", voz.VOZ_POR_DEFECTO))
    ap.add_argument("--solo-control", action="store_true", help="solo cuadros de muestra, sin video")
    ap.add_argument("--muestras", action="store_true", help="también exportar la narración con varias voces")
    a = ap.parse_args()

    ep = yaml.safe_load(open(a.episodio, encoding="utf-8"))
    os.makedirs(a.salida, exist_ok=True)
    tl = armar_linea_de_tiempo(ep, a.salida, a.sin_red, a.voz)
    json.dump({k: v for k, v in tl.items() if not k.startswith("_")}, open(os.path.join(a.salida, "linea.json"), "w"),
              ensure_ascii=False, indent=1)
    momentos = [round((e["ini"] + e["fin"]) / 2 + 0.8, 1) for e in tl["escenas"]]
    cuadros_de_control(tl, a.salida, momentos)
    if a.solo_control:
        return
    au = tl["_audio"]
    wav = os.path.join(a.salida, "mezcla.wav")
    audio.mezclar(tl["duracion"], au["voces"], au["ambientes"], au["golpes"], au["roces"], au["tics"], wav)
    muda = os.path.join(a.salida, "imagen.mp4")
    filmar(tl, muda, a.fps)
    final = os.path.join(a.salida, "video.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", muda, "-i", wav, "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k",
                    "-shortest", final], check=True)
    if a.muestras and not a.sin_red:
        muestras_de_voz(ep, a.salida)
    print("Listo:", final, f"({tl['duracion']:.1f} s)")


if __name__ == "__main__":
    main()
