"""Envío del guion aprobado por mail, como archivo .txt.

Usa una cuenta de Gmail con "contraseña de aplicación" guardada en los secretos del repositorio:
  MAIL_USUARIO  la dirección de Gmail que envía (por ejemplo la del canal)
  MAIL_CLAVE    la contraseña de aplicación de 16 letras de esa cuenta (no la contraseña normal)
  MAIL_DESTINO  opcional: a quién llega (por defecto nexosaludtucuman@gmail.com)
Si faltan, no envía y lo avisa: el guion igual queda adjunto en el aviso de GitHub.
"""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage

DESTINO = "nexosaludtucuman@gmail.com"


def configurado() -> bool:
    return bool(os.environ.get("MAIL_USUARIO") and os.environ.get("MAIL_CLAVE"))


def enviar_txt(asunto: str, cuerpo: str, nombre_archivo: str, contenido: str) -> str:
    """Devuelve a quién lo mandó. Lanza RuntimeError si no hay cuenta configurada o el envío falla."""
    usuario, clave = os.environ.get("MAIL_USUARIO", ""), os.environ.get("MAIL_CLAVE", "").replace(" ", "")
    destino = os.environ.get("MAIL_DESTINO") or DESTINO
    if not (usuario and clave):
        raise RuntimeError("falta configurar la cuenta que envía (secretos MAIL_USUARIO y MAIL_CLAVE)")
    msj = EmailMessage()
    msj["From"], msj["To"], msj["Subject"] = f"Punto Límite <{usuario}>", destino, asunto
    msj.set_content(cuerpo)
    msj.add_attachment(contenido.encode("utf-8"), maintype="text", subtype="plain", filename=nombre_archivo)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
            s.login(usuario, clave)
            s.send_message(msj)
    except (smtplib.SMTPException, OSError) as e:
        raise RuntimeError(f"Gmail rechazó el envío ({e.__class__.__name__}: {str(e)[:150]})") from e
    return destino


def enviar_archivos(asunto: str, cuerpo: str, archivos: list[str]) -> str:
    """Un mail con varios adjuntos (zip, txt). Gmail admite hasta 25 MB por mail: el que llama los reparte."""
    usuario, clave = os.environ.get("MAIL_USUARIO", ""), os.environ.get("MAIL_CLAVE", "").replace(" ", "")
    destino = os.environ.get("MAIL_DESTINO") or DESTINO
    if not (usuario and clave):
        raise RuntimeError("falta configurar la cuenta que envía (secretos MAIL_USUARIO y MAIL_CLAVE)")
    msj = EmailMessage()
    msj["From"], msj["To"], msj["Subject"] = f"Punto Límite <{usuario}>", destino, asunto
    msj.set_content(cuerpo)
    for ruta in archivos:
        tipo = ("application", "zip") if ruta.endswith(".zip") else ("text", "plain")
        msj.add_attachment(open(ruta, "rb").read(), maintype=tipo[0], subtype=tipo[1],
                           filename=os.path.basename(ruta))
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=120) as s:
            s.login(usuario, clave)
            s.send_message(msj)
    except (smtplib.SMTPException, OSError) as e:
        raise RuntimeError(f"Gmail rechazó el envío ({e.__class__.__name__}: {str(e)[:150]})") from e
    return destino
