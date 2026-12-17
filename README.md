# Punto Límite

Sistema de producción de documentales de historia real para el canal de YouTube
**Punto Límite** (@PuntoLimiteHistoria). Corre en GitHub Actions, con costo $0.

## Cómo funciona

1. **Episodio en YAML** (`episodios/…`): cada escena dice qué narra la voz, qué imagen
   lleva, cómo se mueve la cámara, qué atmósfera tiene y qué datos aparecen en pantalla.
2. **Imágenes**: Cloudflare Workers AI con FLUX.2 klein, en 16:9 nativo. Cada personaje tiene un
   retrato de referencia que se reutiliza en todas sus escenas, así no cambia de cara. Si falla,
   FLUX.1 schnell y después Pexels.
3. **Profundidad 2.5D**: el sujeto se separa del fondo y cada capa se mueve a distinta
   velocidad.
4. **Voz**: voces neuronales gratuitas (edge-tts). Cada cifra aparece justo cuando la voz la dice.
5. **Agregados**: cifras, fichas, contadores, mapas animados, listas y títulos.
6. **Sonido**: ambiente por escena (lluvia, viento, mar, brasas), golpes graves y roces,
   generados por código, sin derechos de autor.
7. **Publicación**: subtítulos `.srt` sincronizados palabra por palabra, capítulos, descripción con
   fuentes, título alternativo para prueba A/B y lista de control (incluida la casilla de contenido sintético).
8. **Entrega**: el video queda en una *Release* y se abre un *issue* para tu aprobación
   (GitHub te avisa por mail). Si faltan las claves de Cloudflare, el trabajo se frena antes de
   gastar tiempo, en vez de entregar un video con imágenes de reemplazo.

La filmación se reparte en varios procesos (uno por núcleo) y después se une sin recodificar.

## Producir una prueba

Pestaña **Actions** → **Producir prueba** → **Run workflow**.

## Claves necesarias (Settings → Secrets and variables → Actions)

| Secreto | Para qué |
|---|---|
| `CLOUDFLARE_ACCOUNT_ID` | Generación de imágenes |
| `CLOUDFLARE_API_TOKEN` | Generación de imágenes (permiso *Workers AI*) |
| `PEXELS_API_KEY` | Respaldo de imágenes (opcional) |

La voz no necesita clave.

## Probar en una computadora

```
pip install -r requirements.txt && python -m playwright install chromium
python -m pl.producir episodios/grafton/gancho.yaml --salida salida --sin-red
```

`--sin-red` usa imágenes de reemplazo y voz muda, para probar el montaje sin conexión.
