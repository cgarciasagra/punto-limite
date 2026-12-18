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


cf_id, cf_tok = os.environ.get("CLOUDFLARE_ACCOUNT_ID", ""), os.environ.get("CLOUDFLARE_API_TOKEN", "")
if cf_id and cf_tok:
    # pedido real y barato a Workers AI: sirve para tokens de usuario y de cuenta
    r = requests.get(f"https://api.cloudflare.com/client/v4/accounts/{cf_id}/ai/models/search?per_page=50",
                     headers={"Authorization": f"Bearer {cf_tok}"}, timeout=30)
    ok = r.ok and r.json().get("success")
    if ok:
        nombres = [m.get("name", "") for m in r.json().get("result", [])]
        flux = [n for n in nombres if "flux" in n]
        fila("Cloudflare Workers AI", True, f"acceso correcto. Modelos de imagen FLUX: {', '.join(flux) or '(ver lista completa)'}")
        # respaldo de texto (gpt-oss-120b, OpenAI compatible): una respuesta corta, menos de un centavo
        try:
            r2 = requests.post(f"https://api.cloudflare.com/client/v4/accounts/{cf_id}/ai/v1/chat/completions",
                               headers={"Authorization": f"Bearer {cf_tok}"}, timeout=90,
                               json={"model": "@cf/openai/gpt-oss-120b",
                                     "messages": [{"role": "user", "content": "Respondé solo: listo"}]})
            txt = r2.json()["choices"][0]["message"]["content"].strip()[:40] if r2.ok else f"HTTP {r2.status_code}: {r2.text[:150]}"
            fila("Cloudflare · respaldo de texto (gpt-oss-120b)", r2.ok, txt)
        except Exception as e:  # noqa: BLE001
            fila("Cloudflare · respaldo de texto (gpt-oss-120b)", False, str(e)[:150])
        # portada final (flux-2-dev): una imagen chica de prueba, ~US$0,01
        try:
            r3 = requests.post(f"https://api.cloudflare.com/client/v4/accounts/{cf_id}/ai/run/@cf/black-forest-labs/flux-2-dev",
                               headers={"Authorization": f"Bearer {cf_tok}"}, timeout=180,
                               files={"prompt": (None, "a lighthouse on a cliff at dusk, photorealistic"),
                                      "width": (None, "512"), "height": (None, "512"), "steps": (None, "20")})
            ok3 = r3.ok and (r3.headers.get("content-type", "").startswith("image") or "image" in r3.text[:200])
            fila("Cloudflare · portadas (flux-2-dev)", ok3, "genera imágenes" if ok3 else f"HTTP {r3.status_code}: {r3.text[:200]}")
        except Exception as e:  # noqa: BLE001
            fila("Cloudflare · portadas (flux-2-dev)", False, str(e)[:150])
    else:
        errores = r.json().get("errors") if r.headers.get("content-type", "").startswith("application/json") else r.text[:200]
        fila("Cloudflare Workers AI", False, f"HTTP {r.status_code}: {errores}. Revisá que el token tenga permiso "
             "Workers AI (Read y Edit) y que CLOUDFLARE_ACCOUNT_ID sea de la misma cuenta.")
else:
    fila("Cloudflare", False, "falta CLOUDFLARE_ACCOUNT_ID o CLOUDFLARE_API_TOKEN")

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
        print(f"   {servicio}: modelos que va a usar el sistema → {', '.join(ia.modelos_de(servicio)[:4])}")
        ia.ROLES = {"prueba": [servicio]}
        resp = ia.pedir("prueba", "Respondé con una sola palabra.", "Decí: listo", tarea="prueba")
        fila(servicio, True, f"responde «{resp[:20]}» con {ia.USO[-1]['modelo']}. Modelos: {', '.join(disp[:12])}")
    except Exception as e:  # noqa: BLE001
        fila(servicio, False, str(e)[:250])

if os.environ.get("PEXELS_API_KEY"):
    r = requests.get("https://api.pexels.com/v1/search?query=sea&per_page=1",
                     headers={"Authorization": os.environ["PEXELS_API_KEY"]}, timeout=30)
    fila("Pexels", r.ok, "responde" if r.ok else r.text[:200])

# Imágenes con Gemini (respaldo gratis cuando se agota la cuota de Cloudflare)
from pl import imagenes  # noqa: E402
try:
    img = imagenes.gemini_imagen("cinematic still, a wooden sailing ship wrecked on dark rocks in a storm, 1864, "
                                 "photorealistic, muted colors, no text")
    if img is not None:
        fila("Gemini imágenes", True, f"genera imágenes ({img.size[0]}x{img.size[1]}) en el plan actual")
    else:
        fila("Gemini imágenes", False, "sin imagen: " + "; ".join(f"{k}: {v[:180]}" for k, v in imagenes.ULTIMO_ERROR.items())
             + (" · cupo de imágenes en 0 (429)" if imagenes.CUPO_AGOTADO["gemini"] else ""))
except Exception as e:  # noqa: BLE001
    fila("Gemini imágenes", False, str(e)[:250])
