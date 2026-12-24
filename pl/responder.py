"""Responde a los comentarios del dueño del canal (también los que llegan contestando el mail de GitHub).

En el aviso de PROPUESTAS (Etapa 1) y en el BUZÓN de temas:
  1 / 2 / 3, o varias: "1 y 3"  → arma guion y pauta de cada una (hasta 3 por semana)
  tema: <caso o idea>           → arma guion y pauta sobre ese tema (podés sumar links)
  guion: <tu texto>             → toma tu guion casi literal y arma la pauta con las reglas
En el aviso de GUION (Etapa 4):
  guion: <texto corregido>      → toma tu versión del guion (con las marcas [id]) y rearma la pauta
  aprobar                       → produce el video (si hay otro en curso, queda en la cola)
  cambios: <qué cambiar>        → reescribe y te manda la versión nueva
En el aviso de VIDEO:
  portada 2 / portada 1 y 3     → versión final de esos bocetos con el mejor modelo (FLUX.2 dev)
  aprobar                       → publica en Facebook (video + Reel) e Instagram (Reel); YouTube lo sube el dueño
  cambios: <qué cambiar>        → corrige el guion y vuelve a producir

Seguridad: el repositorio es público, así que solo se obedece al dueño (lo verifica el workflow y este script).
"""
import base64
import json

from pl import banco, correo, guionista as _gn
import os
import re
import subprocess
import sys

REPO = os.environ.get("GITHUB_REPOSITORY", "")
DUENO = os.environ.get("DUENO", REPO.split("/")[0])
AYUDA_PROPUESTAS = ("Respondé este mail (o comentá acá) con una de estas opciones:\n"
                    "- `1`, `2` o `3`, o varias (`1 y 3`): armo el guion de cada una (hasta 3 por semana).\n"
                    "- `tema: ...`: armo el guion sobre el caso o la idea que escribas (podés sumar links).\n"
                    "- `guion: ...`: pegá tu guion y lo ajusto a las reglas del canal.\n" +
                    "\n**Material extra (opcional):** busco solo notas de diarios sobre el tema. Si querés sumar algo, pegá los links en el mail, o pegá el texto (tus notas de un documental, una transcripción) después de una línea `fuente:`. Los adjuntos por mail no llegan, y los links de YouTube o Netflix no se pueden leer: pegá el texto.")
AYUDA_GUION = ("Respondé este mail (o comentá acá) con:\n"
               "- `aprobar` (o `seguir`): te mando el guion por mail como .txt, sin títulos y una frase por "
               "línea, listo para narrar, y después las imágenes (una por frase) en zips.\n"
               "- `guion:` y pegá tu versión (copiá el bloque ✏️ de arriba y no borres las marcas [entre corchetes]). "
               "También podés adjuntar un .txt comentando en GitHub. La optimizo: verifico los datos con las "
               "fuentes y corrijo lo necesario sin cambiar tu estilo, y te la devuelvo para aprobar.\n"
               "- `cambios: ...`: lo reescribo con lo que pidas y te mando la versión nueva.\n"
               "\n**Material extra (opcional):** busco solo notas de diarios sobre el tema. Si querés sumar algo, pegá los links en el mail, o pegá el texto (tus notas de un documental, una transcripción) después de una línea `fuente:`. Los adjuntos por mail no llegan, y los links de YouTube o Netflix no se pueden leer: pegá el texto.")
AYUDA_BUZON = ("Respondé este mail cuando quieras con:\n- `tema: ...`: el caso o la idea (podés sumar links).\n"
               "- `guion: ...`: tu propio guion; lo ajusto a las reglas del canal.\n"
               "- `banco`: te muestro todos los temas guardados.\n- `B2` (o el código que sea): armo ese tema del banco.\n" +
               "\n**Material extra (opcional):** busco solo notas de diarios sobre el tema. Si querés sumar algo, pegá los links en el mail, o pegá el texto (tus notas de un documental, una transcripción) después de una línea `fuente:`. Los adjuntos por mail no llegan, y los links de YouTube o Netflix no se pueden leer: pegá el texto.")



# cómo se elige una propuesta: "2", "tema 2", "el tema 2", "elijo el 2", "opción número 2", "temas 1 y 3", "B2".
# "tema: ..." (con dos puntos) es un tema propio y no entra acá.
ELECCION = (r"^\s*(?:(?:elijo|eleg[ií]|elegimos|quiero|prefiero|me quedo con|vamos con|voy con|opci[oó]n(?:es)?|"
            r"n[uú]mero|nro\.?|n°|temas?|propuestas?|la|las|el|los|#)\s*)*")

def gh(*args, entrada: str | None = None) -> str:
    r = subprocess.run(["gh", *args], input=entrada, text=True, capture_output=True)
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        raise RuntimeError(f"gh {' '.join(args[:3])} falló")
    return r.stdout.strip()


def texto_adjunto(cuerpo: str) -> str | None:
    """Si el comentario trae un .txt adjunto (subido en GitHub), devuelve su contenido."""
    import requests
    # solo archivos subidos a GitHub (no cualquier link .txt, como el guion.txt que viene citado en el mail)
    for url in re.findall(r"https://github\.com/user-attachments/files/\S+?\.txt", cuerpo or ""):
        try:
            r = requests.get(url.rstrip(")>]"), timeout=30)
            if r.ok and len(r.text) > 50:
                return r.content.decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            continue
    return None


IMAGEN_MD = re.compile(r"!\[([^\]]*)\]\((https://[^)\s]+)\)|<img[^>]*?alt=\"([^\"]*)\"[^>]*?src=\"([^\"]+)\"|"
                       r"<img[^>]*?src=\"([^\"]+)\"[^>]*?alt=\"([^\"]*)\"")


def fotos_del_comentario(cuerpo: str, ruta_ep: str) -> str | None:
    """Fotos que el dueño arrastró al comentario en GitHub. Cada una va a la escena que dice el nombre del archivo
    (g_cerco.jpg → escena g_cerco) o la línea `foto g_cerco:` que tenga arriba. Devuelve el mensaje para el dueño,
    o None si el comentario no trae fotos."""
    halladas = []
    for m in IMAGEN_MD.finditer(cuerpo or ""):
        alt, url = (m.group(1), m.group(2)) if m.group(2) else ((m.group(3), m.group(4)) if m.group(4)
                                                                 else (m.group(6), m.group(5)))
        antes = (cuerpo or "")[:m.start()].rstrip().splitlines()
        pedido = re.match(r"^\s*foto\s+([\w-]+)\s*:?\s*$", antes[-1], re.I) if antes else None
        halladas.append(((pedido.group(1) if pedido else os.path.splitext(alt or "")[0]).strip().lower(), url))
    if not halladas:
        return None
    import requests
    import yaml
    from PIL import Image
    ep = yaml.safe_load(open(ruta_ep, encoding="utf-8"))
    ids = {e["id"].lower(): e["id"] for e in ep["escenas"]}
    carpeta = os.path.join(os.path.dirname(ruta_ep), "fotos")
    os.makedirs(carpeta, exist_ok=True)
    puestas, sin_escena = [], []
    for nombre, url in halladas:
        escena = ids.get(nombre) or ids.get(nombre.replace("-", "_"))
        if not escena:
            sin_escena.append(nombre or "(sin nombre)")
            continue
        try:
            r = requests.get(url, timeout=60, headers={"Authorization": f"token {os.environ.get('GH_TOKEN', '')}"}
                             if "github" in url else {})
            r.raise_for_status()
            destino = os.path.join(carpeta, escena + ".jpg")
            open(destino + ".tmp", "wb").write(r.content)
            Image.open(destino + ".tmp").convert("RGB").save(destino, quality=95)
            os.remove(destino + ".tmp")
            puestas.append(escena)
        except Exception as e:  # noqa: BLE001
            sin_escena.append(f"{escena} (no pude bajarla: {e})")
    msg = []
    if puestas:
        msg.append("📷 Listo, uso tus fotos en: " + ", ".join(f"`{x}`" for x in puestas) +
                   ". En esas escenas va tu foto entera, sin recortarle caras, con zoom lento.")
    if sin_escena:
        msg.append("No supe a qué escena va: " + ", ".join(f"`{x}`" for x in sin_escena) +
                   ". Poné de nombre del archivo el id de la escena (por ejemplo `g_cerco.jpg`), o escribí "
                   "`foto g_cerco:` en la línea de arriba de la foto.\n\nEscenas: " +
                   ", ".join(f"`{e['id']}`" for e in ep["escenas"]))
    return "\n\n".join(msg)


def comentar(numero: int, texto: str) -> None:
    if len(texto) > 64000:  # límite de GitHub para un comentario
        texto = texto[:63000] + "\n\n…(recortado: el resto está en el guion.txt del episodio)"
    gh("issue", "comment", str(numero), "--body-file", "-", entrada=texto)


def nuevo_aviso(titulo: str, cuerpo: str, etiqueta: str) -> str:
    gh("label", "create", etiqueta, "--force", "--color", {"propuestas": "1f6feb", "guion": "8957e5",
                                                          "video": "2ea043", "esperando-cupo": "d29922"}.get(etiqueta, "ededed"))
    if len(cuerpo) > 64000:
        cuerpo = cuerpo[:63000] + "\n\n…(recortado: el resto está en el guion.txt del episodio)"
    return gh("issue", "create", "--title", titulo, "--label", etiqueta, "--body-file", "-", entrada=cuerpo)


def limpiar(texto: str) -> str:
    """Saca la parte citada de un mail de respuesta."""
    lineas = []
    for l in texto.replace("\r", "").split("\n"):
        t = l.strip()
        # la cita del mail ("El vie, 18 dic 2026, 23:37, ... escribió:", a veces en dos líneas), la firma
        # ("--") o un pie agregado ("---")
        if l.startswith(">") or re.match(r"^(El|On) .+(escribió|wrote):\s*$", t) or t in ("--", "---") or \
                re.match(r"^(El|On) \w{3}.*\d{4}", t) or t in ("escribió:", "wrote:"):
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


def proximo_numero() -> int | None:
    """Número que va a tener el próximo issue (issues y PRs comparten la numeración)."""
    try:
        ult = json.loads(gh("api", f"repos/{REPO}/issues?state=all&sort=created&direction=desc&per_page=1"))
        pr = json.loads(gh("api", f"repos/{REPO}/pulls?state=all&sort=created&direction=desc&per_page=1"))
        return max([x["number"] for x in ult + pr] or [0]) + 1
    except Exception:  # noqa: BLE001
        return None


def seccion_github(ruta: str, numero: int | None) -> str:
    """Cómo usar GitHub desde el mail: el link directo para comentar, las fotos y los archivos."""
    import yaml
    link = f"https://github.com/{REPO}/issues/{numero}#new_comment_field" if numero else None
    try:
        ep = yaml.safe_load(open(ruta, encoding="utf-8"))
        nombres = [n.split()[-1] for n in re.findall(r"\b[A-ZÁÉÍÓÚ][a-záéíóúñ]+(?: [A-ZÁÉÍÓÚ][a-záéíóúñ]+)+", ep.get("titulo", ""))]
        con_gente = [e["id"] for e in ep["escenas"] if e.get("personas") or e.get("personajes")
                     or (e.get("imagen") or {}).get("commons")]
        todas = [e["id"] for e in ep["escenas"]]
    except Exception:  # noqa: BLE001
        con_gente, todas, nombres = [], [], []
    partes = ["### 📷 Subir tus fotos (o archivos) desde GitHub",
              (f"**Link directo:** {link}" if link else "Tocá **View it on GitHub** al pie de este mail."),
              "",
              "1. Abrí el link: te lleva al cuadro de comentario de este aviso (si te lo pide, iniciá sesión en GitHub).",
              "2. Guardá cada foto con el **nombre de la escena** donde va (por ejemplo `g_cerco.jpg`).",
              "3. **Arrastrá todas las fotos juntas** al cuadro (o tocá el ícono 📎 de abajo y elegilas). Esperá a que "
              "terminen de subirse: aparece una línea `![nombre](...)` por cada una.",
              "4. Si querés, escribí `aprobar` en el mismo comentario. Tocá el botón verde **Comment**.",
              "",
              "El sistema te contesta en qué escena puso cada foto: va entera, sin recortar caras, en lugar de la "
              "imagen generada. Las que no tengan foto tuya salen generadas. Las fotos de diarios o de la web tienen "
              "dueño: usarlas es decisión tuya.",
              "",
              "**Otras cosas que podés hacer en ese mismo cuadro:** arrastrar un `.txt` con tu versión del guion (cuenta "
              "como `guion:`), o pegar un texto largo (notas de un documental, una transcripción) debajo de una línea "
              "`fuente:`. Por mail se puede responder todo menos los archivos: GitHub no recibe adjuntos por correo."]
    if con_gente:
        partes += ["", "**Escenas con personas o lugares reales:** " + ", ".join(f"`{x}`" for x in con_gente)]
    if todas:
        partes += ["", "<details><summary>Todas las escenas</summary>\n\n" + ", ".join(f"`{x}`" for x in todas) +
                   "\n\n</details>"]
    return "\n".join(partes)


def enviar_guion(ruta: str, md: str, origen: int) -> str:
    commit([os.path.dirname(ruta)], f"Guion para aprobar: {ruta}")
    cuerpo = (f"@{DUENO} {md}\n\n---\n{AYUDA_GUION}\n\n{seccion_github(ruta, proximo_numero())}"
              f"\n\n<!--EPISODIO:{ruta}-->")
    url = nuevo_aviso(f"📝 Aprobar guion: {os.path.basename(os.path.dirname(ruta))}", cuerpo, "guion")
    comentar(origen, f"Listo, el guion está para aprobar acá: {url}")
    return url


def entregar_guion(ruta: str) -> str:
    """Guion aprobado: .txt para narrar (sin títulos, una frase por línea) por mail y adjunto en el aviso."""
    import yaml
    ep = yaml.safe_load(open(ruta, encoding="utf-8"))
    texto = _gn.guion_lectura(ep)
    carpeta = os.path.dirname(ruta)
    nombre = f"{_gn.slug(ep.get('titulo', 'guion'))[:60]}.txt"
    destino_txt = os.path.join(carpeta, "guion_para_narrar.txt")
    open(destino_txt, "w", encoding="utf-8").write(texto)
    commit([carpeta], f"Guion aprobado para narrar: {ruta}")
    link = f"https://github.com/{REPO}/blob/main/{destino_txt}"
    palabras = len(texto.split())
    try:
        a_quien = correo.enviar_txt(
            f"Guion aprobado: {ep.get('titulo', '')}",
            f"Te paso el guion aprobado de «{ep.get('titulo', '')}» para narrar.\n\n"
            f"{palabras} palabras · unos {round(palabras / 150)} minutos · una frase por línea.\n\n"
            "Título para YouTube: " + ep.get("titulo", "") + "\nAlternativa: " + ep.get("titulo_b", "") +
            "\n\n— Punto Límite", nombre, texto)
        envio = f"Te lo mandé por mail a **{a_quien}** como `{nombre}`."
    except RuntimeError as e:
        envio = f"⚠️ No pude mandarlo por mail: {e}. Bajalo de acá."
    return (f"Aprobado ✅ {envio}\n\n📄 **Guion para narrar:** {link} (botón de descarga arriba a la derecha)\n\n"
            f"<details><summary>Ver el texto</summary>\n\n```\n{texto[:60000]}```\n\n</details>")


def _hay_produccion_en_curso() -> bool:
    for estado in ("in_progress", "queued"):
        datos = json.loads(gh("api", f"repos/{REPO}/actions/workflows/prueba.yml/runs?status={estado}&per_page=5"))
        if datos.get("total_count", 0):
            return True
    cola = json.loads(gh("api", f"repos/{REPO}/issues?labels=esperando-cupo&state=open&per_page=5"))
    return bool(cola)


def producir(ruta: str) -> str:
    """Arranca la producción, o la pone en la cola si ya hay otro video en curso (comparten la cuota diaria)."""
    if _hay_produccion_en_curso():
        nuevo_aviso(f"⏳ En cola: {ruta}", f"@{DUENO} Este video queda **en cola**: hay otro en producción y comparten "
                    "la cuota gratis diaria de imágenes. Arranca solo cuando le toque (las producciones se retoman "
                    f"cada noche a las 21:25) y te aviso por mail cuando esté.\n\n<!--EPISODIO:{ruta}-->",
                    "esperando-cupo")
        return "cola"
    gh("workflow", "run", "prueba.yml", "-f", f"episodio={ruta}", "-f", "ia=true")
    return "ya"


def main() -> None:
    evento = json.load(open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8"))
    autor = evento["comment"]["user"]["login"]
    if autor.lower() != DUENO.lower():
        print(f"Comentario de {autor}: no es el dueño, se ignora.")
        return
    issue = evento["issue"]
    numero, cuerpo_issue = issue["number"], issue.get("body") or ""
    # un aviso ya cerrado (o que se cierra junto con el comentario) no lleva respuesta: cada respuesta es un mail
    try:
        estado = json.loads(gh("api", f"repos/{REPO}/issues/{numero}")).get("state", issue.get("state"))
    except Exception:
        estado = issue.get("state")
    if estado == "closed":
        print(f"Issue #{numero} cerrado: no se responde.")
        return
    etiquetas = {l["name"] for l in issue.get("labels", [])}
    texto = limpiar(evento["comment"]["body"])
    adjunto = texto_adjunto(texto)  # en lo que escribió el dueño, no en la parte citada del mail
    if adjunto and not re.match(r"^\s*gui[oó]n:", texto, re.I):
        texto = "guion: " + adjunto  # un .txt adjunto cuenta como "guion:" con ese texto
    orden = texto.lower().strip()
    print(f"Issue #{numero} {etiquetas}: {orden[:80]!r}")

    try:
        if "propuestas" in etiquetas or "buzon" in etiquetas:
            primera_linea = orden.splitlines()[0] if orden else ""
            numeros = sorted(set(re.findall(r"\b([123])\b", primera_linea)))[:3] if "propuestas" in etiquetas and \
                re.match(ELECCION + r"(?:[123]|b\d+)\b", primera_linea, re.I) else []
            codigos = [c.upper() for c in re.findall(r"\b(b\d+)\b", primera_linea)][:3]
            if not (numeros or codigos) and re.match(ELECCION + r"b\d+\b", primera_linea, re.I):
                codigos = [c.upper() for c in re.findall(r"\b(b\d+)\b", primera_linea)][:3]
            pedidos = []
            if primera_linea.strip() in ("banco", "temas", "carpeta"):
                lista = banco.pendientes()
                comentar(numero, (banco.a_markdown(lista, "📁 Banco de temas") or "El banco está vacío.") +
                         "\nRespondé con el código (por ejemplo `B2`) para que arme ese guion.")
                return
            if orden.startswith("guion:") or orden.startswith("guión:"):
                comentar(numero, "Recibido ✅ Tomo tu guion, lo verifico con fuentes y armo la pauta. Te aviso por mail.")
                open("guion_dueno.txt", "w", encoding="utf-8").write(texto.split(":", 1)[1].strip())
                pedidos.append(("--guion", "guion_dueno.txt"))
            elif re.match(r"^\s*(?:el\s+|mi\s+)?temas?\s*:", orden):  # "tema:", "temas:", "el tema:"
                tema = texto.split(":", 1)[1].strip()
                comentar(numero, f"Recibido ✅ Investigo «{tema[:80]}» y armo guion y pauta. Te aviso por mail.")
                pedidos.append(("--tema", tema))
            elif numeros or codigos:
                datos = json.loads(base64.b64decode(dato_oculto(cuerpo_issue, "DATOS") or "e30=").decode())
                json.dump(datos, open("propuestas.json", "w", encoding="utf-8"), ensure_ascii=False)
                elegidos = numeros + codigos
                comentar(numero, f"Recibido ✅ Armo {'el guion' if len(elegidos) == 1 else 'los guiones'} de "
                                 f"{' y '.join(elegidos)}. Te llega un mail por cada uno.")
                pedidos += [("--oportunidad", "propuestas.json", "--elegida", n) for n in numeros]
                for c in codigos:
                    t = banco.buscar(c)
                    if not t:
                        comentar(numero, f"No encontré el tema {c} en el banco.")
                        continue
                    json.dump({"oportunidades": [t]}, open(f"banco_{c}.json", "w", encoding="utf-8"), ensure_ascii=False)
                    pedidos.append(("--oportunidad", f"banco_{c}.json", "--elegida", "1"))
                    banco.marcar_elegido(c)
                # las propuestas de esta semana que no elegiste quedan guardadas para más adelante
                restantes = [o for k, o in enumerate(datos.get("oportunidades", []), start=1) if str(k) not in numeros]
                nuevos = banco.agregar(restantes)
                commit([banco.RUTA], "Banco de temas actualizado")
                if nuevos:
                    comentar(numero, f"📁 Guardé en el banco los temas que no elegiste ({', '.join(nuevos)}): van a "
                                     "aparecer en los próximos mails para que los elijas cuando quieras.")
            else:
                comentar(numero, "No entendí la respuesta. " + (AYUDA_PROPUESTAS if "propuestas" in etiquetas else AYUDA_BUZON))
                return
            for pedido in pedidos:
                ruta, md = guionista(*pedido)
                enviar_guion(ruta, md, numero)
            if "propuestas" in etiquetas:
                gh("issue", "close", str(numero))

        elif "guion" in etiquetas or "video" in etiquetas:
            ruta = dato_oculto(cuerpo_issue, "EPISODIO")
            if not ruta:
                comentar(numero, "No encuentro el archivo del episodio en este aviso.")
                return
            fotos = fotos_del_comentario(evento["comment"]["body"], ruta)
            if fotos is not None:
                commit([os.path.join(os.path.dirname(ruta), "fotos")], "Fotos del dueño para el episodio")
                comentar(numero, fotos)
                if not re.search(r"^\s*(aprobar|aprobado|apruebo|ok|dale|seguir|cambios?:|guion:|guión:)", orden, re.M):
                    return
                orden = re.sub(r"(?s)^.*?(?=^\s*(aprobar|aprobado|apruebo|ok|dale|seguir|cambios?:|guion:|guión:))", "",
                               orden, count=1, flags=re.M)
            if orden.startswith("guion:") or orden.startswith("guión:"):
                comentar(numero, "Recibido ✅ Optimizo tu versión: verifico los datos con las fuentes y corrijo solo "
                                 "lo necesario, sin cambiar tu estilo. Te la devuelvo por mail para aprobar.")
                open("guion_editado.txt", "w", encoding="utf-8").write(texto.split(":", 1)[1])
                if re.search(r"^\s*\[[\w-]+\]\s*$", texto, re.M):
                    ruta, md = guionista("--revisar", ruta, "--editado", "guion_editado.txt")
                else:  # lo reescribió sin las marcas: se toma como guion nuevo, respetándolo casi literal
                    ruta, md = guionista("--revisar", ruta, "--cambios",
                                         "Reemplazá toda la narración por este texto del dueño, respetándolo casi "
                                         "literal, y rearmá la pauta: " + texto.split(":", 1)[1])
                commit([os.path.dirname(ruta)], "Guion corregido por el dueño")
                comentar(numero, f"@{DUENO} Tu versión, optimizada:\n\n{md}\n\n---\n{AYUDA_GUION}\n\n"
                                 f"{seccion_github(ruta, numero)}")
            elif "video" in etiquetas and re.match(r"^\s*portadas?\b", orden):
                numeros = sorted(set(re.findall(r"\b([123])\b", orden)))
                tag = dato_oculto(cuerpo_issue, "TAG")
                if not numeros or not tag:
                    comentar(numero, "Decime qué boceto querés en versión final: `portada 1`, `portada 2`, "
                                     "`portada 3` o varios (`portada 1 y 3`).")
                    return
                gh("workflow", "run", "portada_final.yml", "-f", f"tag={tag}", "-f", f"numeros={' '.join(numeros)}",
                   "-f", f"episodio={ruta}", "-f", f"aviso={numero}")
                comentar(numero, f"Recibido ✅ Hago la versión final de {'la portada' if len(numeros) == 1 else 'las portadas'} "
                                 f"{' y '.join(numeros)} con el mejor modelo (2 opciones cada una). Te llega en unos minutos.")
            elif re.match(r"^\s*(aprobar|aprobado|apruebo|ok|dale|si|sí|seguir|sigue|seguimos|adelante)\b", orden):
                if "guion" in etiquetas:
                    comentar(numero, entregar_guion(ruta))
                    gh("workflow", "run", "imagenes_guion.yml", "-f", f"episodio={ruta}", "-f", f"aviso={numero}")
                    comentar(numero, "🖼️ Ya empecé las imágenes: una por frase, numeradas como las líneas del guion "
                                     "y con lo importante a la derecha (el lado izquierdo queda libre para vos). Te "
                                     "llegan por mail en zips cuando estén, en 1 o 2 horas. Si se acaba la cuota "
                                     "gratis del día, siguen solas a las 21:25.")
                else:
                    tag = dato_oculto(cuerpo_issue, "TAG")
                    if tag:
                        yt = re.search(r"https?://(?:www\.)?(?:youtube\.com/(?:watch\?v=|shorts/)|youtu\.be/)[\w-]+", texto)
                        gh("workflow", "run", "publicar.yml", "-f", f"tag={tag}", "-f", f"aviso={numero}",
                           "-f", f"youtube={yt.group(0) if yt else ''}")
                        comentar(numero, "Aprobado ✅ Estoy publicando el Reel en Facebook e Instagram"
                                         + (" con el link al video de YouTube" if yt else
                                            " (la próxima vez respondé `aprobar` y el link de YouTube, y lo agrego "
                                            "al texto del Reel)") + ". Te aviso por mail con los links en unos minutos.\n\n"
                                         "YouTube lo seguís subiendo vos (casilla de contenido sintético: Sí, "
                                         "subtítulos y las 3 portadas).")
                    else:
                        comentar(numero, "Aprobado ✅ No encontré el release de este video, así que no pude "
                                         "publicarlo en Facebook e Instagram. Subilo a mano con los archivos de arriba.")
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
                    comentar(numero, f"@{DUENO} Versión nueva:\n\n{md}\n\n---\n{AYUDA_GUION}\n\n"
                                     f"{seccion_github(ruta, numero)}")
            else:
                comentar(numero, "No entendí la respuesta. " + AYUDA_GUION)
    except Exception as e:  # noqa: BLE001
        comentar(numero, f"⚠️ No pude completar el pedido: {e}\n\nVolvé a intentarlo o escribilo de otra forma.")
        raise


if __name__ == "__main__":
    main()
