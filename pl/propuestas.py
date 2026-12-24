"""Etapa 1 · Búsqueda de competencia y oportunidades (automática).

1. Busca en YouTube (YouTube Data API) videos largos en español de los últimos 60 días en los dos rubros:
   (A) Historia narrativa: casos reales, supervivencia, giros históricos, personajes y episodios atrapantes;
   (B) Crimen: robos y estafas emblemáticos o extraordinarios, capos de la mafia, narcotraficantes y sus
       historias de vida, asesinatos FAMOSOS contados como historia (sin sangre), desapariciones y muertes sin resolver célebres.
2. Para cada canal toma sus últimos 30 videos y mide cada video contra la mediana y el promedio del canal.
   Se queda con los outliers claros (5 veces la mediana o más).
3. Un modelo de IA analiza los mejores: qué ángulo usaron, por qué funcionó, qué dejaron sin profundizar
   y cuál es nuestra vuelta de rosca (un caso real documentado, no político ni de actualidad).
4. Devuelve las 3 mejores oportunidades en Markdown para el aviso, y en JSON para elegir después.

Uso: python -m pl.propuestas --salida propuestas.md --json propuestas.json
"""
import argparse
import datetime as dt
import json
import os
import re
import statistics

import requests

from . import banco, ia

API = "https://www.googleapis.com/youtube/v3"
CONSULTAS = {
    "Historia": ["historia real increíble", "naufragio historia real", "sobrevivió historia real",
                 "expedición perdida", "historia que nadie te contó", "misterio histórico documental",
                 "rescate imposible historia", "vida cotidiana edad media", "el peor error de la historia"],
    "Crimen": ["el robo del siglo", "atraco más grande de la historia", "estafa más grande de la historia",
               "estafador legendario", "historia de la mafia", "capo de la mafia historia real",
               "narcotraficante historia de vida", "cártel documental historia", "fuga de prisión historia real",
               "caso criminal real documental", "asesinato más famoso de la historia", "crimen que conmocionó al mundo",
               "caso que conmocionó al país", "crimen sin resolver más famoso",
               "desaparición misteriosa caso real", "caso sin resolver documental", "muerte misteriosa sin resolver"],
}
# Lo que explota en inglés también vale: el tema ya está probado y en español suele haber menos competencia.
CONSULTAS_EN = {
    "Historia": ["incredible true survival story", "shipwreck true story documentary", "lost expedition documentary",
                 "history mystery documentary", "the worst mistake in history"],
    "Crimen": ["biggest heist in history", "greatest con artist story", "mafia boss true story documentary",
               "cartel kingpin documentary", "famous murder case documentary", "unsolved disappearance case"],
}
# Y en otros idiomas grandes de YouTube: un caso que explota en portugués, francés, alemán o italiano suele estar
# casi sin contar en español.
CONSULTAS_OTRAS = {
    "pt": {"Historia": ["história real incrível documentário", "naufrágio história real", "sobreviveu história real"],
           "Crimen": ["maior assalto da história", "golpista mais famoso história", "caso criminal real documentário"]},
    "fr": {"Historia": ["histoire vraie incroyable documentaire", "naufrage histoire vraie"],
           "Crimen": ["le casse du siècle", "affaire criminelle célèbre documentaire", "escroc légendaire"]},
    "de": {"Historia": ["unglaubliche wahre Geschichte Doku", "Schiffbruch wahre Geschichte"],
           "Crimen": ["größter Raub der Geschichte", "berühmter Kriminalfall Doku"]},
    "it": {"Historia": ["storia vera incredibile documentario"],
           "Crimen": ["la rapina del secolo", "caso criminale famoso documentario", "boss della mafia storia vera"]},
}
BANDERA = {"en": "🇬🇧 inglés", "pt": "🇧🇷 portugués", "fr": "🇫🇷 francés", "de": "🇩🇪 alemán", "it": "🇮🇹 italiano"}
MIN_DURACION = 8 * 60
FACTOR_OUTLIER = 5


def _get(ruta: str, **params) -> dict:
    params["key"] = os.environ["YOUTUBE_API_KEY"]
    r = requests.get(f"{API}/{ruta}", params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def _segundos(iso: str) -> int:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    h, mi, se = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + se


def _videos(ids: list[str]) -> list[dict]:
    salida = []
    for k in range(0, len(ids), 50):
        datos = _get("videos", part="snippet,statistics,contentDetails", id=",".join(ids[k:k + 50]))
        salida += datos.get("items", [])
    return salida


def es_espanol(v: dict) -> bool:
    sn = v.get("snippet", {})
    idioma = (sn.get("defaultAudioLanguage") or sn.get("defaultLanguage") or "").lower()
    if idioma:
        return idioma.startswith("es")
    t = f" {sn.get('title', '')} {sn.get('description', '')[:300]} ".lower()
    es = sum(t.count(w) for w in (" de ", " la ", " el ", " que ", " los ", " en ", " y ", " del ", " una ", "ó", "í", "ñ"))
    en = sum(t.count(w) for w in (" the ", " of ", " and ", " to ", " how ", " what ", " his ", " was "))
    return es > en


def buscar(dias: int = 60) -> list[dict]:
    desde = (dt.datetime.utcnow() - dt.timedelta(days=dias)).strftime("%Y-%m-%dT%H:%M:%SZ")
    candidatos, idioma_busqueda = {}, {}
    for lengua, tabla in (("es", CONSULTAS), ("en", CONSULTAS_EN), *CONSULTAS_OTRAS.items()):
        for rubro, consultas in tabla.items():
            for q in consultas:
                try:
                    res = _get("search", part="id", q=q, type="video", publishedAfter=desde, relevanceLanguage=lengua,
                               videoDuration="long", order="viewCount", maxResults=25)
                except requests.HTTPError as e:
                    print(f"  búsqueda '{q}' falló: {e}")
                    continue
                for it in res.get("items", []):
                    candidatos.setdefault(it["id"]["videoId"], rubro)
                    idioma_busqueda.setdefault(it["id"]["videoId"], lengua)
    print(f"  videos encontrados: {len(candidatos)}")
    videos = [v for v in _videos(list(candidatos))
              if _segundos(v.get("contentDetails", {}).get("duration", "")) >= MIN_DURACION
              and v.get("snippet", {}).get("liveBroadcastContent", "none") == "none"
              and (es_espanol(v) or idioma_busqueda.get(v["id"], "es") != "es")]
    canales = {v["snippet"]["channelId"] for v in videos}
    info_canal = {}
    for cid in canales:
        try:
            c = _get("channels", part="contentDetails,statistics,snippet", id=cid)["items"][0]
            subidas = c["contentDetails"]["relatedPlaylists"]["uploads"]
            ultimos = _get("playlistItems", part="contentDetails", playlistId=subidas, maxResults=30)
            ids = [i["contentDetails"]["videoId"] for i in ultimos.get("items", [])]
            vistas = [int(v.get("statistics", {}).get("viewCount", 0)) for v in _videos(ids)]
            if len(vistas) < 8:
                continue
            info_canal[cid] = {"nombre": c["snippet"]["title"], "url": c["snippet"].get("customUrl", ""),
                               "subs": int(c["statistics"].get("subscriberCount", 0)),
                               "mediana": statistics.median(vistas), "promedio": statistics.mean(vistas),
                               "titulos": [], "n": len(vistas)}
        except Exception as e:  # noqa: BLE001
            print(f"  canal {cid}: {e}")
    outliers = []
    for v in videos:
        c = info_canal.get(v["snippet"]["channelId"])
        if not c or c["subs"] > 1_500_000:
            continue
        vistas = int(v.get("statistics", {}).get("viewCount", 0))
        x_med = vistas / max(c["mediana"], 1)
        if x_med < FACTOR_OUTLIER or vistas < 20_000:
            continue
        outliers.append({
            "rubro": candidatos[v["id"]], "titulo": v["snippet"]["title"], "id": v["id"],
            "url": f"https://www.youtube.com/watch?v={v['id']}", "canal": c["nombre"],
            "canal_url": f"https://www.youtube.com/{c['url']}" if c["url"] else "",
            "subs": c["subs"], "vistas": vistas, "x_mediana": round(x_med, 1),
            "x_promedio": round(vistas / max(c["promedio"], 1), 1),
            "publicado": v["snippet"]["publishedAt"][:10],
            "minutos": round(_segundos(v.get("contentDetails", {}).get("duration", "")) / 60),
            "descripcion": v["snippet"].get("description", "")[:500],
            "idioma": "es" if es_espanol(v) else idioma_busqueda.get(v["id"], "en"),
        })
    outliers.sort(key=lambda o: o["x_mediana"], reverse=True)
    print(f"  outliers claros: {len(outliers)}")
    return outliers[:25]


def cobertura_es(caso: str) -> dict:
    """Cuántos videos en español ya cuentan ese caso y cuánto rindieron (los 2 últimos años)."""
    desde = (dt.datetime.utcnow() - dt.timedelta(days=730)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        res = _get("search", part="id", q=caso, type="video", relevanceLanguage="es", publishedAfter=desde,
                   order="viewCount", maxResults=10)
        vids = [v for v in _videos([i["id"]["videoId"] for i in res.get("items", [])]) if es_espanol(v)
                and _segundos(v.get("contentDetails", {}).get("duration", "")) >= 240]  # sin Shorts
        vistas = sorted((int(v.get("statistics", {}).get("viewCount", 0)) for v in vids), reverse=True)
        return {"videos": len(vids), "mayor": vistas[0] if vistas else 0,
                "top": [v["snippet"]["title"] for v in vids[:3]]}
    except Exception as e:  # noqa: BLE001
        print(f"  cobertura de '{caso}': {e}")
        return {}


def analizar(outliers: list[dict], hechos: list[str]) -> dict:
    sistema = ("Sos estratega de contenido de un canal de YouTube en español de documentales largos (8 a 12 min) "
               "narrados por su conductor. Rubros: "
               "historia narrativa y crimen (robos y estafas emblemáticos, capos de la mafia, narcotraficantes y sus "
               "historias de vida, asesinatos famosos contados como historia, desapariciones y muertes sin resolver "
               "célebres). Objetivo: "
               "máxima monetización a costo cero, apto para anunciantes: nada de política ni actualidad, nada que "
               "glorifique el delito (la historia muestra el costo y la caída), nada de sangre ni detalles "
               "sanguinarios, nada de casos con víctimas menores. En asesinatos, desapariciones y muertes sin resolver, "
               "SOLO casos famosos o emblemáticos: que conmocionaron a un país o al mundo y tienen amplia cobertura "
               "documentada (juicios, libros, prensa de la época, documentales). Nada de crímenes poco conocidos de "
               "personas privadas. Respondé en español y en JSON.")
    pedido = (
        "Estos son videos recientes (últimos 60 días) que rindieron muy por encima de su canal. Elegí las 3 MEJORES "
        "oportunidades para nosotros (de Historia o de Crimen; idealmente mezclá). Para cada una:\n"
        "- rubro, referencia (canal, título, url, vistas, x_mediana, x_promedio, suscriptores)\n"
        "- por_que_funciono (ángulo, título, emoción)\n- que_les_falto (lo que no profundizaron o no bajaron a tierra)\n"
        "- vuelta_de_rosca: un CASO REAL DISTINTO, documentado, con fuentes públicas, que use el mismo patrón y "
        "permita cifras y contrastes en pantalla. Nombrá el caso concreto.\n- titulo_propuesto (máx. 70 caracteres)\n"
        "- consulta_wikipedia: 2 o 3 títulos de artículos de Wikipedia (en o es) del caso, para investigarlo.\n"
        "- caso_en_espanol: cómo se busca ese caso en YouTube en español (3 a 6 palabras).\n"
        "Hay referencias en otros idiomas (inglés, portugués, francés, alemán, italiano): valen igual o más, porque "
        "prueban que el tema engancha y en español suele estar poco contado. En ese caso explicá en vuelta_de_rosca "
        "cómo adaptarlo al público hispano (o qué caso equivalente más cercano usar). La vuelta de rosca es nuestro "
        "aporte: un ángulo, una pregunta o un dato que el video de referencia no explotó.\n"
        "Además: fuera_del_podio (1 línea) y recomendacion (cuál de las 3 y por qué, 2 líneas).\n"
        "Formato: {\"oportunidades\": [...], \"fuera_del_podio\": \"\", \"recomendacion\": \"\"}\n\n"
        f"Temas que ya hicimos (no repetir): {', '.join(hechos) or 'ninguno'}\n\n"
        f"VIDEOS:\n{json.dumps(outliers, ensure_ascii=False, indent=1)}")
    return ia.pedir("investigador", sistema, pedido, como_json=True, tarea="etapa 1: oportunidades")


def _mil(n: int) -> str:
    return f"{int(n):,}".replace(",", ".")


def a_markdown(datos: dict) -> str:
    md = []
    for i, o in enumerate(datos.get("oportunidades", [])[:3], start=1):
        ref = o.get("referencia", {})
        md += [f"### {i} · {o.get('rubro', '').upper()} — {o.get('titulo_propuesto', '')}", "",
               f"**Referencia:** [{ref.get('titulo', '')}]({ref.get('url', '')}) de {ref.get('canal', '')} "
               f"({ref.get('suscriptores', '?')} suscriptores): {ref.get('vistas', '?')} vistas, "
               f"{ref.get('x_mediana', '?')} veces su mediana y {ref.get('x_promedio', '?')} veces su promedio.", "",
               f"**Por qué funcionó:** {o.get('por_que_funciono', '')}", "",
               f"**Lo que les faltó:** {o.get('que_les_falto', '')}", "",
               f"**Nuestra vuelta de rosca:** {o.get('vuelta_de_rosca', '')}", ""]
        c = o.get("cobertura_es") or {}
        if ref.get("idioma") in BANDERA:
            md += [f"{BANDERA[ref['idioma']].split()[0]} **Tema probado en {BANDERA[ref['idioma']].split()[1]}.**", ""]
        if c:
            if c.get("videos", 0) == 0 or c.get("mayor", 0) < 50_000:
                md += [f"🟢 **Hueco en español:** {c.get('videos', 0)} videos en español sobre este caso en los "
                       f"últimos 2 años (el mayor, {_mil(c.get('mayor', 0))} vistas).", ""]
            else:
                md += [f"🟡 **Ya contado en español:** {c['videos']} videos (el mayor, {_mil(c['mayor'])} vistas: "
                       f"«{(c.get('top') or [''])[0][:70]}»). El público se renueva: vale con un ángulo propio.", ""]
    if datos.get("fuera_del_podio"):
        md += [f"**Fuera del podio:** {datos['fuera_del_podio']}", ""]
    if datos.get("recomendacion"):
        md += [f"**Recomendación:** {datos['recomendacion']}", ""]
    return "\n".join(md)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--salida", default="propuestas.md")
    ap.add_argument("--json", default="propuestas.json")
    a = ap.parse_args()
    hechos = sorted(os.listdir("episodios")) if os.path.isdir("episodios") else []
    guardados = banco.pendientes()
    hechos += [f"{t.get('titulo_propuesto', '')} (ya está en el banco)" for t in guardados]
    outliers = buscar()
    if not outliers:
        raise SystemExit("No se encontraron outliers claros esta semana.")
    datos = analizar(outliers, hechos)
    por_url = {o["url"]: o for o in outliers}
    for o in datos.get("oportunidades", []):  # completar los números con los datos reales medidos
        ref = o.setdefault("referencia", {})
        real = por_url.get(ref.get("url", "")) or next((x for x in outliers if x["titulo"] == ref.get("titulo")), None)
        if real:
            ref.update({"titulo": real["titulo"], "canal": real["canal"], "idioma": real.get("idioma", "es"), "suscriptores": f"{real['subs']:,}".replace(",", "."),
                        "vistas": f"{real['vistas']:,}".replace(",", "."), "x_mediana": real["x_mediana"],
                        "x_promedio": real["x_promedio"]})
    for o in datos.get("oportunidades", []):
        if o.get("caso_en_espanol"):
            o["cobertura_es"] = cobertura_es(o["caso_en_espanol"])
    datos["_outliers"] = outliers
    json.dump(datos, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # del banco: primero los que tienen hueco en español, después los más nuevos
    orden = sorted(guardados, key=lambda t: (not (t.get("cobertura_es") or {}).get("mayor", 1e9) < 50_000,
                                             t.get("guardado", "")), reverse=False)
    texto = a_markdown(datos) + "\n" + banco.a_markdown(orden[:banco.MOSTRAR])
    if len(guardados) > banco.MOSTRAR:
        texto += f"\n_Hay {len(guardados)} temas en el banco: respondé `banco` en el buzón para verlos todos._\n"
    open(a.salida, "w", encoding="utf-8").write(texto)
    print(texto)


if __name__ == "__main__":
    main()
