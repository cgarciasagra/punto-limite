"""Responde a los comentarios del dueño del canal (también los que llegan contestando el mail de GitHub).

En el aviso de PROPUESTAS (Etapa 1):
  1 / 2 / 3  (o "elijo 2")      → arma guion y pauta de esa oportunidad
  tema: <caso o idea>           → arma guion y pauta sobre ese tema (podés sumar links)
  guion: <tu texto>             → toma tu guion casi literal y arma la pauta con las reglas
En el aviso de GUION (Etapa 4):
  aprobar                       → produce el video
  cambios: <qué cambiar>        → reescribe y te manda la versión nueva
En el aviso de VIDEO:
  aprobar                       → queda aprobado para publicar
  cambios: <qué cambiar>        → corrige el guion y vuelve a producir

Seguridad: el repositorio es público, así que solo se obedece al dueño (lo verifica el workflow y este script).
"""
import base64
import json
import os
import re
import subprocess
import sys

REPO = os.environ.get("GITHUB_REPOSITORY", "")
DUENO = os.environ.get("DUENO", REPO.split("/")[0])
AYUDA_PROPUESTAS = ("Respondé este mail (o comentá acá) con una de estas opciones:\n"
                    "- `1`, `2` o `3`: armo el guion de esa propuesta.\n"
                    "- `tema: ...`: armo el guion sobre el caso o la idea que escribas (podés sumar links).\n"
                    "- `guion: ...`: pegá tu guion y armo la pauta con las reglas del canal.")
AYUDA_GUION = ("Respondé este mail (o comentá acá) con:\n- `aprobar`: produzco el video.\n"
               "- `cambios: ...`: lo reescribo con lo que pidas y te mando la versión nueva.")


def gh(*args, entrada: str | None = None) -> str:
    r = subprocess.run(["gh", *args], input=entrada, text=True, capture_output=True)
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        raise RuntimeError(f"gh {' '.join(args[:3])} falló")
    return r.stdout.strip()


def comentar(numero: int, texto: str) -> None:
    gh("issue", "comment", str(numero), "--body-file", "-", entrada=texto)


def nuevo_aviso(titulo: str, cuerpo: str, etiqueta: str) -> str:
    gh("label", "create", etiqueta, "--force", "--color", {"propuestas": "1f6feb", "guion": "8957e5",
                                                          "video": "2ea043", "esperando-cupo": "d29922"}.get(etiqueta, "ededed"))
    return gh("issue", "create", "--title", titulo, "--label", etiqueta, "--body-file", "-", entrada=cuerpo)


def limpiar(texto: str) -> str:
    """Saca la parte citada de un mail de respuesta."""
    lineas = []
    for l in texto.replace("\r", "").split("\n"):
        if l.startswith(">") or re.match(r"^(El|On) .+(escribió|wrote):\s*$", l.strip()) or l.strip() == "--":
            break
        lineas.append(l)
    return "\n".join(lineas).strip()


def dato_oculto(cuerpo: str, clave: str) -> str | None:
    m = re.search(rf"<!--{clave}:(.*?)-->", cuerpo or "", re.S)
    return m.group(1).strip() if m else None


def commit(rutas: list[str], mensaje: str) -> None:
    subprocess.run(["git", "config", "user.name", "Punto Límite"], check=True)
    subprocess.run(["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], check=True)
    subprocess.run(["git", "add", *rutas], check=True)
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
        subprocess.run(["git", "commit", "-m", mensaje], check=True)
        subprocess.run(["git", "pull", "--rebase", "-q"], check=True)
        subprocess.run(["git", "push", "-q"], check=True)


def guionista(*args) -> tuple[str, str]:
    """Corre las Etapas 2-4 y devuelve (ruta del episodio, markdown para aprobar)."""
    r = subprocess.run([sys.executable, "-m", "pl.guionista", *args, "--salida-md", "aprobacion.md"],
                       text=True, capture_output=True)
    print(r.stdout[-3000:], r.stderr[-3000:])
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout) else "error")
    ruta = r.stdout.strip().splitlines()[-1]
    return ruta, open("aprobacion.md", encoding="utf-8").read()


def enviar_guion(ruta: str, md: str, origen: int) -> str:
    commit([os.path.dirname(ruta)], f"Guion para aprobar: {ruta}")
    cuerpo = f"@{DUENO} {md}\n\n---\n{AYUDA_GUION}\n\n<!--EPISODIO:{ruta}-->"
    url = nuevo_aviso(f"📝 Aprobar guion: {os.path.basename(os.path.dirname(ruta))}", cuerpo, "guion")
    comentar(origen, f"Listo, el guion está para aprobar acá: {url}")
    return url


def producir(ruta: str) -> None:
    gh("workflow", "run", "prueba.yml", "-f", f"episodio={ruta}", "-f", "ia=true")


def main() -> None:
    evento = json.load(open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8"))
    autor = evento["comment"]["user"]["login"]
    if autor.lower() != DUENO.lower():
        print(f"Comentario de {autor}: no es el dueño, se ignora.")
        return
    issue = evento["issue"]
    numero, cuerpo_issue = issue["number"], issue.get("body") or ""
    etiquetas = {l["name"] for l in issue.get("labels", [])}
    texto = limpiar(evento["comment"]["body"])
    orden = texto.lower().strip()
    print(f"Issue #{numero} {etiquetas}: {orden[:80]!r}")

    try:
        if "propuestas" in etiquetas:
            m = re.match(r"^\s*(?:elijo|elegimos|opci[oó]n|la|el|vamos con)?\s*(?:la|el)?\s*#?\s*([123])\b", orden)
            if orden.startswith("guion:") or orden.startswith("guión:"):
                comentar(numero, "Recibido ✅ Tomo tu guion, lo verifico con fuentes y armo la pauta. Te aviso por mail.")
                open("guion_dueno.txt", "w", encoding="utf-8").write(texto.split(":", 1)[1].strip())
                ruta, md = guionista("--guion", "guion_dueno.txt")
            elif orden.startswith("tema:"):
                tema = texto.split(":", 1)[1].strip()
                comentar(numero, f"Recibido ✅ Investigo «{tema[:80]}» y armo guion y pauta. Te aviso por mail.")
                ruta, md = guionista("--tema", tema)
            elif m:
                datos = json.loads(base64.b64decode(dato_oculto(cuerpo_issue, "DATOS") or "e30=").decode())
                json.dump(datos, open("propuestas.json", "w", encoding="utf-8"), ensure_ascii=False)
                comentar(numero, f"Recibido ✅ Armo el guion de la opción {m.group(1)}. Te aviso por mail.")
                ruta, md = guionista("--oportunidad", "propuestas.json", "--elegida", m.group(1))
            else:
                comentar(numero, "No entendí la respuesta. " + AYUDA_PROPUESTAS)
                return
            enviar_guion(ruta, md, numero)
            gh("issue", "close", str(numero))

        elif "guion" in etiquetas or "video" in etiquetas:
            ruta = dato_oculto(cuerpo_issue, "EPISODIO")
            if not ruta:
                comentar(numero, "No encuentro el archivo del episodio en este aviso.")
                return
            if re.match(r"^\s*(aprobar|aprobado|apruebo|ok|dale|si|sí)\b", orden):
                if "guion" in etiquetas:
                    producir(ruta)
                    comentar(numero, "Aprobado ✅ Arranqué la producción del video. Si la cuota gratis de imágenes "
                                     "del día no alcanza, sigue sola al día siguiente. Te aviso por mail cuando esté.")
                else:
                    comentar(numero, "Aprobado ✅ El video queda listo para publicar. Antes de subirlo revisá la "
                                     "lista de control de `publicacion.md` (casilla de contenido sintético, "
                                     "subtítulos y miniaturas).")
                gh("issue", "close", str(numero))
            elif orden.startswith("cambios:") or orden.startswith("cambio:"):
                cambios = texto.split(":", 1)[1].strip()
                comentar(numero, "Recibido ✅ Aplico los cambios y te mando la versión nueva por mail.")
                ruta, md = guionista("--revisar", ruta, "--cambios", cambios)
                commit([os.path.dirname(ruta)], f"Cambios pedidos: {cambios[:60]}")
                if "video" in etiquetas:
                    producir(ruta)
                    comentar(numero, f"Cambios aplicados y producción relanzada.\n\n{md}")
                else:
                    comentar(numero, f"@{DUENO} Versión nueva:\n\n{md}\n\n---\n{AYUDA_GUION}")
            else:
                comentar(numero, "No entendí la respuesta. " + AYUDA_GUION)
    except Exception as e:  # noqa: BLE001
        comentar(numero, f"⚠️ No pude completar el pedido: {e}\n\nVolvé a intentarlo o escribilo de otra forma.")
        raise


if __name__ == "__main__":
    main()
