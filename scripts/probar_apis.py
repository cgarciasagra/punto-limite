"""Prueba cada servicio con un pedido mínimo y lista los modelos disponibles. No imprime ninguna clave."""
import os

import requests

from pl import ia


def fila(nombre, ok, detalle):
    print(f"{'✅' if ok else '❌'} {nombre}: {detalle}")


def modelos(url, cabeceras, clave_lista, filtro=""):
    r = requests.get(url, headers=cabeceras, timeout=30)
    r.raise_for_status()
    nombres = [m.get("id") or m.get("name", "").split("/")[-1] for m in r.json().get(clave_lista, [])]
    return [n for n in nombres if filtro in n]


if os.environ.get("CLOUDFLARE_API_TOKEN"):
    r = requests.get("https://api.cloudflare.com/client/v4/user/tokens/verify",
                     headers={"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}"}, timeout=30)
    fila("Cloudflare", r.ok and r.json().get("success"), "token válido" if r.ok else r.text[:200])
else:
    fila("Cloudflare", False, "falta CLOUDFLARE_API_TOKEN")

for servicio, url, cab, lista, filtro in [
    ("gemini", "https://generativelanguage.googleapis.com/v1beta/models?pageSize=100",
     {"x-goog-api-key": (ia.claves("gemini") or [""])[0]}, "models", "flash"),
    ("groq", "https://api.groq.com/openai/v1/models",
     {"Authorization": f"Bearer {os.environ.get('GROQ_API_KEY', '')}"}, "data", ""),
    ("openrouter", "https://openrouter.ai/api/v1/models",
     {"Authorization": f"Bearer {os.environ.get('OPENROUTER_API_KEY', '')}"}, "data", ":free"),
]:
    if servicio == "gemini":
        print(f"   claves de Gemini cargadas: {len(ia.claves('gemini'))} (1 principal + respaldo)")
    if not ia.disponible(servicio):
        fila(servicio, False, "sin clave")
        continue
    try:
        disp = modelos(url, cab, lista, filtro)
        ia.ROLES = {"prueba": [servicio]}
        resp = ia.pedir("prueba", "Respondé con una sola palabra.", "Decí: listo", tarea="prueba")
        fila(servicio, True, f"responde «{resp[:20]}» con {ia.USO[-1]['modelo']}. Modelos: {', '.join(disp[:12])}")
    except Exception as e:  # noqa: BLE001
        fila(servicio, False, str(e)[:250])

if os.environ.get("PEXELS_API_KEY"):
    r = requests.get("https://api.pexels.com/v1/search?query=sea&per_page=1",
                     headers={"Authorization": os.environ["PEXELS_API_KEY"]}, timeout=30)
    fila("Pexels", r.ok, "responde" if r.ok else r.text[:200])
