"""Banco de temas: las propuestas que no se eligieron quedan guardadas para próximas semanas.

Archivo: temas/banco.yaml (se puede leer y editar a mano en GitHub).
Cada tema tiene un código corto (B1, B2, ...) que se usa para elegirlo por mail: "B2", o "1 y B3".
"""
import datetime as dt
import os
import re
import unicodedata

import yaml

RUTA = os.path.join("temas", "banco.yaml")
MOSTRAR = 5  # cuántos temas del banco aparecen en cada mail de propuestas


def _clave(o: dict) -> str:
    texto = o.get("caso_en_espanol") or o.get("titulo_propuesto") or ""
    s = unicodedata.normalize("NFD", texto.lower())
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()


def _nombres(o: dict) -> set[str]:
    """Nombres propios del caso (Amberes, Notarbartolo, Shackleton...) para detectar el mismo tema con otro título."""
    texto = f"{o.get('titulo_propuesto', '')} {o.get('vuelta_de_rosca', '')} {o.get('caso_en_espanol', '')}"
    vacias = {"La", "El", "Los", "Las", "Un", "Una", "De", "Del", "Y", "En", "Con", "Por", "Para", "Su", "Sus", "Nuestra",
              "Como", "Cómo", "Qué", "Que", "Sin", "Al", "Lo", "Es", "Fue"}
    return {w.strip(".,:;()'\"«»") for w in texto.split() if w[:1].isupper() and w.strip(".,:;()'\"«»") not in vacias
            and len(w) > 3}


def _mismo_caso(a: dict, b: dict) -> bool:
    na, nb = _nombres(a), _nombres(b)
    return _clave(a) == _clave(b) or (len(na & nb) >= 2 and len(na & nb) / max(1, min(len(na), len(nb))) >= 0.4)


def cargar() -> list[dict]:
    if not os.path.exists(RUTA):
        return []
    return yaml.safe_load(open(RUTA, encoding="utf-8")) or []


def guardar(temas: list[dict]) -> None:
    os.makedirs(os.path.dirname(RUTA), exist_ok=True)
    with open(RUTA, "w", encoding="utf-8") as f:
        f.write("# Banco de temas de Punto Límite: propuestas guardadas para próximas semanas.\n"
                "# estado: pendiente | elegido. Se pueden borrar o editar a mano.\n")
        yaml.safe_dump(temas, f, allow_unicode=True, sort_keys=False, width=110)


def agregar(oportunidades: list[dict]) -> list[str]:
    """Suma al banco las oportunidades que no estén ya; devuelve los códigos nuevos."""
    temas = cargar()
    siguiente = max([int(t["codigo"][1:]) for t in temas if re.match(r"B\d+$", t.get("codigo", ""))] or [0]) + 1
    nuevos = []
    for o in oportunidades:
        if not _clave(o) or any(_mismo_caso(o, t) for t in temas):
            continue
        t = dict(o, codigo=f"B{siguiente}", estado="pendiente", guardado=dt.date.today().isoformat())
        temas.append(t)
        nuevos.append(t["codigo"])
        siguiente += 1
    guardar(temas)
    return nuevos


def pendientes() -> list[dict]:
    return [t for t in cargar() if t.get("estado") == "pendiente"]


def buscar(codigo: str) -> dict | None:
    return next((t for t in cargar() if t.get("codigo", "").upper() == codigo.upper()), None)


def marcar_elegido(codigo: str) -> None:
    temas = cargar()
    for t in temas:
        if t.get("codigo", "").upper() == codigo.upper():
            t["estado"] = "elegido"
            t["elegido"] = dt.date.today().isoformat()
    guardar(temas)


def linea(t: dict) -> str:
    c = t.get("cobertura_es") or {}
    marca = ""
    if c:
        marca = " 🟢 hueco en español" if (c.get("videos", 0) == 0 or c.get("mayor", 0) < 50_000) else " 🟡 ya contado en español"
    if (t.get("referencia") or {}).get("idioma") == "en":
        marca += " 🇬🇧"
    return (f"- **{t['codigo']}** · {t.get('rubro', '')} — {t.get('titulo_propuesto', '')}{marca}  \n"
            f"  {str(t.get('vuelta_de_rosca', ''))[:220]}")


def a_markdown(temas: list[dict], titulo: str = "📁 Del banco de temas") -> str:
    if not temas:
        return ""
    return "\n".join([f"### {titulo}", ""] + [linea(t) for t in temas]) + "\n"
