"""Reparto del trabajo entre los servicios de IA.

Cada tarea del video tiene un ROL y cada rol tiene una lista ordenada de servicios:
se usa el primero que esté configurado y, si falla (caída, error, cupo agotado),
pasa al siguiente servicio. Nunca se rota entre cuentas del mismo servicio para
estirar cupos gratis: eso viola los términos y pone en riesgo todas las cuentas.

Rol             Qué hace                                         Orden
investigador    Lee las fuentes largas y verifica cada dato      gemini > openrouter > groq
critico         Revisa el guion como un editor exigente           gemini > groq > openrouter
redactor        Prompts de imagen precisos de época, títulos     groq > gemini > openrouter
ojo             Revisa cada imagen generada (errores, anacron.)  gemini > openrouter > cloudflare

Cloudflare (gpt-oss-120b y un modelo de visión) va siempre último: es pago (centavos) y solo se usa
cuando fallan o se agotan los servicios gratis, para que el sistema no se frene.

Los modelos se pueden cambiar sin tocar código con variables de entorno
(PL_GEMINI_MODELO, PL_GROQ_MODELO, PL_OPENROUTER_MODELO), porque los nombres
de modelos cambian seguido.
"""
import base64
import json
import os
import re
import time

import requests

ROLES = {
    "investigador": ["gemini", "openrouter", "groq", "cloudflare"],
    "critico": ["gemini", "groq", "openrouter", "cloudflare"],
    "redactor": ["groq", "gemini", "openrouter", "cloudflare"],
    "ojo": ["gemini", "openrouter", "cloudflare"],
    # planifica las imágenes de cada escena: necesita el modelo más capaz (comprensión de la frase y continuidad)
    "director": ["gemini", "openrouter", "groq", "cloudflare"],
}

MODELOS = {
    "gemini": [m for m in [os.environ.get("PL_GEMINI_MODELO"), "gemini-flash-latest", "gemini-flash-lite-latest"] if m],
    # para verificar datos y revisar imágenes se prueba primero el modelo más capaz; si el plan gratis no
    # lo incluye (404/429) se pasa solo al siguiente
    "gemini_pro": [m for m in [os.environ.get("PL_GEMINI_MODELO_PRO"), "gemini-pro-latest"] if m],
    "groq": [m for m in [os.environ.get("PL_GROQ_MODELO"), "llama-3.3-70b-versatile", "llama-3.1-8b-instant"] if m],
    "openrouter": [m for m in [os.environ.get("PL_OPENROUTER_MODELO"), "openrouter/free"] if m],
    # respaldo pago de Cloudflare: texto con gpt-oss-120b; imágenes con un modelo de visión
    "cloudflare": [m for m in [os.environ.get("PL_CLOUDFLARE_MODELO"), "@cf/openai/gpt-oss-120b"] if m],
    "cloudflare_vision": [m for m in [os.environ.get("PL_CLOUDFLARE_VISION"),
                                      "@cf/mistralai/mistral-small-3.1-24b-instruct",
                                      "@cf/meta/llama-4-scout-17b-16e-instruct"] if m],
}

CLAVES = {
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "cloudflare": "CLOUDFLARE_API_TOKEN",
}

# Si un modelo configurado ya no existe, se busca uno disponible en la lista del servicio, en este orden.
PREFERENCIAS = {
    "groq": [r"gpt-oss-120b", r"llama-4.*maverick", r"llama-4.*scout", r"llama-3\.3-70b", r"qwen.*32b", r"70b",
             r"gpt-oss-20b", r"llama"],
    "gemini": [r"^gemini-flash-latest$", r"^gemini-3[\.\d]*-flash$", r"^gemini-2\.5-flash$", r"flash-lite"],
}
_DISPONIBLES = {}


def disponibles(servicio: str) -> list[str]:
    """Modelos de texto que el servicio ofrece hoy (se consulta una vez por corrida)."""
    if servicio in _DISPONIBLES:
        return _DISPONIBLES[servicio]
    ids = []
    try:
        c = claves(servicio)[0]
        if servicio == "groq":
            r = requests.get("https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {c}"}, timeout=30)
            ids = [m["id"] for m in r.json().get("data", []) if not re.search(r"whisper|tts|guard|playai|orpheus", m["id"])]
        elif servicio == "gemini":
            r = requests.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
                             headers={"x-goog-api-key": c}, timeout=30)
            ids = [m["name"].split("/")[-1] for m in r.json().get("models", [])
                   if "generateContent" in m.get("supportedGenerationMethods", [])]
    except Exception:  # noqa: BLE001
        pass
    _DISPONIBLES[servicio] = ids
    return ids


def modelos_de(servicio: str) -> list[str]:
    configurados = MODELOS.get(servicio, [])
    hay = disponibles(servicio) if servicio in PREFERENCIAS else []
    if not hay:
        return configurados
    lista = [m for m in configurados if m in hay]
    for patron in PREFERENCIAS[servicio]:
        lista += [m for m in hay if re.search(patron, m) and m not in lista and "preview" not in m][:1]
    return lista or configurados


AGOTADOS = set()  # (servicio, modelo) que ya dieron cupo agotado en esta corrida
USO = []  # registro de qué servicio hizo cada tarea, para el informe


class SinServicio(RuntimeError):
    pass


def claves(servicio: str) -> list[str]:
    """Clave principal y de respaldo (GEMINI_API_KEY, GEMINI_API_KEY_2, ...).

    Las de respaldo se usan solo si la principal está caída, revocada o rechazada (errores 401/403/5xx),
    nunca para seguir pidiendo cuando se agotó el cupo gratis (429): eso sería esquivar el límite del
    servicio y va contra sus términos.
    """
    base = CLAVES[servicio]
    lista = [os.environ.get(base)] + [os.environ.get(f"{base}_{i}") for i in range(2, 10)]
    return [c for c in lista if c]


def disponible(servicio: str) -> bool:
    return bool(claves(servicio))


def _gemini(modelo: str, sistema: str, texto: str, imagenes: list[bytes], como_json: bool, clave: str) -> str:
    partes = [{"text": texto}] + [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(i).decode()}}
                                  for i in imagenes]
    cuerpo = {"contents": [{"role": "user", "parts": partes}],
              "systemInstruction": {"parts": [{"text": sistema}]},
              "generationConfig": {"temperature": 0.4}}
    if como_json:
        cuerpo["generationConfig"]["responseMimeType"] = "application/json"
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                      headers={"x-goog-api-key": clave}, json=cuerpo, timeout=90 if imagenes else 180)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
    c = r.json()["candidates"][0]
    return "".join(p.get("text", "") for p in c["content"]["parts"])


def _openai_compatible(url: str, clave: str, modelo: str, sistema: str, texto: str, imagenes: list[bytes],
                       como_json: bool) -> str:
    contenido = [{"type": "text", "text": texto}] + [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(i).decode()}}
        for i in imagenes]
    cuerpo = {"model": modelo, "temperature": 0.4,
              "messages": [{"role": "system", "content": sistema},
                           {"role": "user", "content": contenido if imagenes else texto}]}
    if como_json:
        cuerpo["response_format"] = {"type": "json_object"}
    r = requests.post(url, headers={"Authorization": f"Bearer {clave}"}, json=cuerpo, timeout=240)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]["content"]


def _llamar(servicio: str, modelo: str, sistema: str, texto: str, imagenes: list[bytes], como_json: bool,
            clave: str) -> str:
    if servicio == "gemini":
        return _gemini(modelo, sistema, texto, imagenes, como_json, clave)
    if servicio == "groq":
        return _openai_compatible("https://api.groq.com/openai/v1/chat/completions", clave,
                                  modelo, sistema, texto, imagenes, como_json)
    if servicio == "cloudflare":
        cuenta = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
        return _openai_compatible(f"https://api.cloudflare.com/client/v4/accounts/{cuenta}/ai/v1/chat/completions",
                                  clave, modelo, sistema, texto, imagenes, como_json)
    return _openai_compatible("https://openrouter.ai/api/v1/chat/completions", clave,
                              modelo, sistema, texto, imagenes, como_json)


def _a_json(texto: str):
    texto = texto.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", texto, re.S)
    if m:
        texto = m.group(1)
    ini = min([i for i in (texto.find("{"), texto.find("[")) if i >= 0], default=0)
    return json.loads(texto[ini:])


def pedir(rol: str, sistema: str, texto: str, imagenes: list[bytes] | None = None, como_json: bool = False,
          tarea: str = ""):
    """Pide la tarea al mejor servicio disponible para ese rol, con reemplazo automático."""
    imagenes = imagenes or []
    errores = []
    for servicio in ROLES[rol]:
        if not disponible(servicio):
            continue
        if imagenes and servicio == "groq":
            continue  # los modelos de Groq que usamos no ven imágenes
        modelos = modelos_de(servicio)
        if servicio == "cloudflare" and imagenes:
            modelos = MODELOS["cloudflare_vision"]
        if servicio == "gemini" and rol in ("investigador", "ojo", "director"):
            pro = [m for m in MODELOS["gemini_pro"] if not disponibles("gemini") or m in disponibles("gemini")]
            modelos = pro + modelos
        for modelo in modelos:
            if (servicio, modelo) in AGOTADOS:
                continue
            for clave in claves(servicio):
                try:
                    t0 = time.time()
                    salida = _llamar(servicio, modelo, sistema, texto, imagenes, como_json, clave)
                    resultado = _a_json(salida) if como_json else salida.strip()
                    USO.append({"tarea": tarea or rol, "servicio": servicio, "modelo": modelo,
                                "segundos": round(time.time() - t0, 1)})
                    return resultado
                except Exception as e:  # noqa: BLE001
                    msg = str(e)
                    errores.append(f"{servicio}/{modelo}: {msg[:160]}")
                    if "HTTP 429" in msg:
                        AGOTADOS.add((servicio, modelo))
                        break  # cupo agotado: otro modelo u otro servicio, no otra clave
                    if "HTTP 404" in msg or ("HTTP 400" in msg and "API key" not in msg):
                        break  # el modelo no existe o el pedido es inválido: siguiente modelo
                    if any(c in msg for c in ("HTTP 401", "HTTP 403", "API key")):
                        continue  # clave revocada o rechazada: probar la de respaldo
                    time.sleep(3)  # caída momentánea (5xx, red): un reintento con la siguiente clave
    raise SinServicio(f"Ningún servicio pudo hacer '{tarea or rol}'. " + " | ".join(errores[-4:]))


def informe_uso() -> str:
    if not USO:
        return "No se usó ningún servicio de IA de texto."
    filas = ["| Tarea | Servicio | Modelo | Segundos |", "|---|---|---|---|"]
    filas += [f"| {u['tarea']} | {u['servicio']} | {u['modelo']} | {u['segundos']} |" for u in USO]
    return "\n".join(filas)


def buscar_en_google(pregunta: str, maximo: int = 8) -> list[str]:
    """Búsqueda web con Gemini (herramienta google_search). Devuelve los links de las páginas que usó.
    Solo con la clave principal; si no hay servicio o se agotó el cupo, devuelve [] y se sigue sin esto."""
    links = _buscar_con_groq(pregunta, maximo)
    if links:
        return links
    cl = claves("gemini")
    if not cl:
        return []
    cuerpo = {"contents": [{"role": "user", "parts": [{"text": pregunta}]}], "tools": [{"google_search": {}}],
              "generationConfig": {"temperature": 0.2}}
    for modelo in (modelos_de("gemini") or ["gemini-flash-latest"])[:3]:
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                              headers={"x-goog-api-key": cl[0]}, json=cuerpo, timeout=120)
            if r.status_code != 200:
                print(f"  búsqueda web ({modelo}): HTTP {r.status_code}")
                continue
            meta = r.json()["candidates"][0].get("groundingMetadata", {})
            links = [c["web"]["uri"] for c in meta.get("groundingChunks", []) if c.get("web", {}).get("uri")]
            USO.append({"tarea": "búsqueda web de fuentes", "servicio": "gemini", "modelo": modelo, "segundos": 0})
            return list(dict.fromkeys(links))[:maximo]
        except Exception as e:  # noqa: BLE001
            print(f"  búsqueda web ({modelo}): {e}")
    return []


def _buscar_con_groq(pregunta: str, maximo: int) -> list[str]:
    """Groq con su herramienta de búsqueda web (browser_search, cupo gratis). Devuelve los links que encontró."""
    cl = claves("groq")
    if not cl:
        return []
    for modelo in ("openai/gpt-oss-120b", "openai/gpt-oss-20b"):
        try:
            r = requests.post("https://api.groq.com/openai/v1/chat/completions", timeout=180,
                              headers={"Authorization": f"Bearer {cl[0]}"},
                              json={"model": modelo, "tools": [{"type": "browser_search"}],
                                    "messages": [{"role": "user", "content": pregunta +
                                    " Al final, listá los links (URL completas) de las notas que usaste, uno por línea."}]})
            if r.status_code != 200:
                print(f"  búsqueda web ({modelo}): HTTP {r.status_code} {r.text[:120]}")
                continue
            msg = r.json()["choices"][0]["message"]
            texto = (msg.get("content") or "") + "\n" + (msg.get("reasoning") or "")
            texto += "\n" + json.dumps(msg.get("executed_tools") or [], ensure_ascii=False)
            for t in msg.get("executed_tools") or []:
                for res in ((t.get("search_results") or {}).get("results") or []):
                    texto += "\n" + (res.get("url") or "")
            links = [re.split(r"\\n|\\", u)[0].rstrip(").,]>*") for u in re.findall(r"https?://[^\s)\]>\"']+", texto)]
            # solo notas: nada de portadas de sitios ni de buscadores
            links = [u for u in links if len(re.sub(r"^https?://[^/]+", "", u).strip("/")) > 12
                     and not re.search(r"exa\.ai|google\.|bing\.|duckduckgo|search\?", u)]
            links = [u for u in dict.fromkeys(links) if not re.search(r"youtube|youtu\.be|netflix|facebook|instagram|"
                                                                      r"tiktok|twitter|x\.com", u)]
            USO.append({"tarea": "búsqueda web de fuentes", "servicio": "groq", "modelo": modelo, "segundos": 0})
            if links:
                return links[:maximo]
        except Exception as e:  # noqa: BLE001
            print(f"  búsqueda web ({modelo}): {e}")
    return []
