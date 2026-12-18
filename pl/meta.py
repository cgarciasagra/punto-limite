"""Publicación automática en Facebook e Instagram (API oficial de Meta, gratis).

Se usa SOLO cuando el dueño aprueba el video final (`aprobar` en el aviso del video):
  - Facebook: el video completo con subtítulos quemados (video_facebook.mp4) y el Reel (reel_instagram.mp4).
  - Instagram: el Reel (reel_instagram.mp4), compartido también en el feed.
YouTube se sigue subiendo a mano (la API deja privados los videos de proyectos sin verificar).

Credenciales (secretos de GitHub):
  META_USER_TOKEN  token de usuario de larga duración (60 días) con permisos de página e Instagram.
                   Con él se obtiene el token de la página en cada corrida.
  META_PAGE_TOKEN  (opcional) token de página directo; si está, se usa este.
  META_PAGE_ID     (opcional) id de la página; por defecto, Punto Límite.

Uso:
  python -m pl.meta comprobar                 → muestra página, Instagram vinculado y días de vigencia del token
  python -m pl.meta publicar --dir descargas  → publica lo que haya en la carpeta
  python -m pl.meta vencimiento               → sale con código 3 si el token vence en menos de 10 días
"""
import argparse
import json
import os
import sys
import time

import requests

VERSION = "v21.0"
API = f"https://graph.facebook.com/{VERSION}"
API_VIDEO = f"https://graph-video.facebook.com/{VERSION}"
PAGINA_POR_DEFECTO = "1621052684415795"  # Punto Límite (id de la API; el de la dirección web es otro)
TROZO = 32 * 1024 * 1024  # 32 MB por parte en la subida reanudable


class ErrorMeta(RuntimeError):
    pass


def _r(resp: requests.Response) -> dict:
    try:
        datos = resp.json()
    except ValueError:
        datos = {"texto": resp.text[:300]}
    if resp.status_code >= 400 or (isinstance(datos, dict) and "error" in datos):
        err = datos.get("error", datos) if isinstance(datos, dict) else datos
        msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
        raise ErrorMeta(f"Meta respondió {resp.status_code}: {msg}")
    return datos


def credenciales() -> tuple[str, str]:
    """Devuelve (id de la página, token de la página)."""
    pagina = os.environ.get("META_PAGE_ID") or PAGINA_POR_DEFECTO
    directo = os.environ.get("META_PAGE_TOKEN")
    if directo:
        return pagina, directo
    usuario = os.environ.get("META_USER_TOKEN")
    if not usuario:
        raise ErrorMeta("Falta el secreto META_USER_TOKEN (ver CONECTAR_META.md).")
    datos = _r(requests.get(f"{API}/me/accounts", params={
        "fields": "id,name,access_token", "limit": 100, "access_token": usuario}, timeout=30))
    paginas = datos.get("data", [])
    for p in paginas:
        if p["id"] == pagina:
            return pagina, p["access_token"]
    if not os.environ.get("META_PAGE_ID"):  # sin id fijado: la página que se llame Punto Límite
        for p in paginas:
            if "punto l" in p.get("name", "").lower():
                return p["id"], p["access_token"]
    nombres = ", ".join(f"{p['name']} ({p['id']})" for p in datos.get("data", [])) or "ninguna"
    raise ErrorMeta(f"El token no administra la página {pagina}. Páginas que ve: {nombres}. "
                    "Al generar el token, marcá la página Punto Límite.")


def instagram_de(pagina: str, token: str) -> str | None:
    datos = _r(requests.get(f"{API}/{pagina}", params={
        "fields": "instagram_business_account", "access_token": token}, timeout=30))
    return (datos.get("instagram_business_account") or {}).get("id")


def dias_de_vigencia() -> float | None:
    """Días que le quedan a META_USER_TOKEN (None si no vence o no se puede saber)."""
    tok = os.environ.get("META_USER_TOKEN")
    if not tok:
        return None
    datos = _r(requests.get(f"{API}/debug_token", params={"input_token": tok, "access_token": tok}, timeout=30))
    vence = datos.get("data", {}).get("expires_at") or 0
    return None if not vence else (vence - time.time()) / 86400


# ---------- Facebook ----------

def video_facebook(pagina: str, token: str, ruta: str, titulo: str, descripcion: str) -> str:
    """Sube el video largo a la página con la subida reanudable por partes. Devuelve el id."""
    tam = os.path.getsize(ruta)
    ini = _r(requests.post(f"{API_VIDEO}/{pagina}/videos", data={
        "upload_phase": "start", "file_size": tam, "access_token": token}, timeout=60))
    sesion, desde, hasta = ini["upload_session_id"], int(ini["start_offset"]), int(ini["end_offset"])
    with open(ruta, "rb") as f:
        while desde < hasta:
            f.seek(desde)
            parte = f.read(min(hasta - desde, TROZO))
            for intento in range(4):
                try:
                    r = _r(requests.post(f"{API_VIDEO}/{pagina}/videos", data={
                        "upload_phase": "transfer", "upload_session_id": sesion,
                        "start_offset": desde, "access_token": token},
                        files={"video_file_chunk": ("parte.bin", parte)}, timeout=600))
                    break
                except (ErrorMeta, requests.RequestException):
                    if intento == 3:
                        raise
                    time.sleep(10 * (intento + 1))
            desde, hasta = int(r["start_offset"]), int(r["end_offset"])
            print(f"  facebook: {desde * 100 // tam}% subido", flush=True)
    fin = _r(requests.post(f"{API_VIDEO}/{pagina}/videos", data={
        "upload_phase": "finish", "upload_session_id": sesion, "title": titulo[:255],
        "description": descripcion, "published": "true", "access_token": token}, timeout=120))
    if not fin.get("success", True):
        raise ErrorMeta("Facebook no confirmó la publicación del video.")
    return fin.get("video_id") or ini.get("video_id", "")


def reel_facebook(pagina: str, token: str, ruta: str, descripcion: str) -> str:
    ini = _r(requests.post(f"{API}/{pagina}/video_reels", data={
        "upload_phase": "start", "access_token": token}, timeout=60))
    vid = ini["video_id"]
    with open(ruta, "rb") as f:
        _r(requests.post(ini.get("upload_url", f"https://rupload.facebook.com/video-upload/{VERSION}/{vid}"),
                         headers={"Authorization": f"OAuth {token}", "offset": "0",
                                  "file_size": str(os.path.getsize(ruta))}, data=f, timeout=600))
    _r(requests.post(f"{API}/{pagina}/video_reels", data={
        "upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
        "description": descripcion, "access_token": token}, timeout=120))
    return vid


# ---------- Instagram ----------

def reel_instagram(ig: str, token: str, ruta: str, texto: str) -> str:
    """Sube el Reel por la subida reanudable (sin necesidad de un link público). Devuelve el permalink."""
    cont = _r(requests.post(f"{API}/{ig}/media", data={
        "media_type": "REELS", "upload_type": "resumable", "caption": texto[:2200],
        "share_to_feed": "true", "access_token": token}, timeout=60))
    cid = cont["id"]
    with open(ruta, "rb") as f:
        _r(requests.post(cont.get("uri", f"https://rupload.facebook.com/ig-api-upload/{VERSION}/{cid}"),
                         headers={"Authorization": f"OAuth {token}", "offset": "0",
                                  "file_size": str(os.path.getsize(ruta))}, data=f, timeout=600))
    for _ in range(60):  # hasta 10 minutos procesando
        estado = _r(requests.get(f"{API}/{cid}", params={
            "fields": "status_code,status", "access_token": token}, timeout=30))
        if estado.get("status_code") == "FINISHED":
            break
        if estado.get("status_code") in ("ERROR", "EXPIRED"):
            raise ErrorMeta(f"Instagram no pudo procesar el Reel: {estado.get('status')}")
        time.sleep(10)
    else:
        raise ErrorMeta("Instagram tardó demasiado en procesar el Reel.")
    pub = _r(requests.post(f"{API}/{ig}/media_publish", data={"creation_id": cid, "access_token": token},
                           timeout=60))
    link = _r(requests.get(f"{API}/{pub['id']}", params={"fields": "permalink", "access_token": token},
                           timeout=30))
    return link.get("permalink", pub["id"])


# ---------- CLI ----------

def _leer(ruta: str) -> str:
    return open(ruta, encoding="utf-8").read().strip() if os.path.exists(ruta) else ""


def publicar(carpeta: str) -> list[str]:
    pagina, token = credenciales()
    ig = instagram_de(pagina, token)
    hechos, errores = [], []
    titulo = (_leer(f"{carpeta}/titulos_youtube.txt").splitlines() or ["Punto Límite"])[0]
    titulo = titulo.lstrip("0123456789.-) ").strip() or "Punto Límite"
    texto_fb = _leer(f"{carpeta}/texto_facebook.txt")
    texto_ig = _leer(f"{carpeta}/texto_instagram.txt") or texto_fb
    largo, reel = f"{carpeta}/video_facebook.mp4", f"{carpeta}/reel_instagram.mp4"

    youtube = os.environ.get("PL_YOUTUBE_URL", "").strip()
    if youtube:  # el Reel invita a ver el video completo en YouTube
        llamado = f"▶️ Video completo en YouTube: {youtube}"
        texto_fb = f"{texto_fb}\n\n{llamado}".strip()
        texto_ig = f"{texto_ig}\n\n▶️ Video completo en YouTube (link en la bio)".strip()
    pasos = []
    # Facebook va solo con el Reel vertical (atrae hacia el video completo en YouTube); el horizontal largo, solo
    # si se pide explícitamente
    if os.path.exists(largo) and os.environ.get("PL_FB_VIDEO_LARGO") == "1":
        pasos.append(("Facebook · video completo", lambda: "https://www.facebook.com/" +
                      video_facebook(pagina, token, largo, titulo, texto_fb)))
    if os.path.exists(reel):
        pasos.append(("Facebook · Reel", lambda: "https://www.facebook.com/reel/" +
                      reel_facebook(pagina, token, reel, texto_fb)))
        if ig:
            pasos.append(("Instagram · Reel", lambda: reel_instagram(ig, token, reel, texto_ig)))
        else:
            errores.append("Instagram · Reel: la página no tiene una cuenta de Instagram profesional vinculada.")
    for nombre, paso in pasos:
        try:
            print(f"Publicando {nombre}...", flush=True)
            hechos.append(f"✅ {nombre}: {paso()}")
        except Exception as e:  # noqa: BLE001 — se informa y se sigue con lo demás
            errores.append(f"❌ {nombre}: {e}")
    return hechos + errores


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("accion", choices=["comprobar", "publicar", "vencimiento"])
    ap.add_argument("--dir", default="descargas")
    ap.add_argument("--informe", default="informe_meta.md")
    a = ap.parse_args()
    try:
        if a.accion == "comprobar":
            pagina, token = credenciales()
            datos = _r(requests.get(f"{API}/{pagina}", params={"fields": "name", "access_token": token}, timeout=30))
            ig = instagram_de(pagina, token)
            usuario = None
            if ig:
                usuario = _r(requests.get(f"{API}/{ig}", params={"fields": "username", "access_token": token},
                                          timeout=30)).get("username")
            dias = dias_de_vigencia()
            print(json.dumps({"pagina": datos.get("name"), "instagram": usuario,
                              "dias_de_vigencia": None if dias is None else round(dias)}, ensure_ascii=False))
        elif a.accion == "vencimiento":
            dias = dias_de_vigencia()
            print(f"Días de vigencia del token de Meta: {dias}")
            if dias is not None and dias < 10:
                sys.exit(3)
        else:
            lineas = publicar(a.dir)
            open(a.informe, "w", encoding="utf-8").write("\n".join(f"- {l}" for l in lineas) + "\n")
            print("\n".join(lineas))
            if any(l.startswith("❌") for l in lineas):
                sys.exit(1)
    except ErrorMeta as e:
        open(a.informe, "w", encoding="utf-8").write(f"- ❌ {e}\n")
        print(e, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
