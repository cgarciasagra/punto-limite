"""Manda (o vuelve a mandar) el guion de un episodio para narrar: parte las frases largas, guarda el episodio y
envía el .txt por mail. Uso: python -m pl.entregar episodios/<caso>/episodio.yaml [--aviso N]"""
import argparse

import yaml

from pl import guionista, responder


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("episodio")
    ap.add_argument("--aviso", type=int, default=0, help="número de issue donde dejar el resultado")
    a = ap.parse_args()
    ep = yaml.safe_load(open(a.episodio, encoding="utf-8"))
    antes = len(guionista.frases_largas(ep))
    ep = guionista.acortar_frases(ep, vueltas=3)
    guionista.validar(ep)
    guionista.guardar(ep, a.episodio.rsplit("/", 1)[0])
    print(f"frases largas: {antes} → {len(guionista.frases_largas(ep))}")
    texto = responder.entregar_guion(a.episodio)
    if a.aviso:
        responder.comentar(a.aviso, texto)
    print(texto[:600])


if __name__ == "__main__":
    main()
