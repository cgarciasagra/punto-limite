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

**Ritmo de imágenes:** cada escena se divide sola en tomas de ~5 segundos (variable `PL_DURACION_TOMA`),
cortadas donde la voz hace una pausa. Cada toma tiene su propia imagen, escrita por la IA para la frase que
se escucha en ese momento. Un video de 10 minutos lleva ~100 imágenes. En el YAML, `tomas: [...]` fija los
prompts a mano y `tomas: 1` deja una escena con una sola imagen. Si el cupo diario de Cloudflare se agota,
las imágenes hechas quedan en caché y la corrida siguiente continúa desde ahí.

La filmación se reparte en varios procesos (uno por núcleo) y después se une sin recodificar.

## Cómo se usa (todo por mail)

1. **Lunes 9:40:** te llega un mail de GitHub con 3 oportunidades (Etapa 1) de **historia narrativa** y **crimen**
   (robos y estafas emblemáticos, capos de la mafia, narcotraficantes y sus historias de vida, asesinatos famosos contados
   como historia, desapariciones y muertes sin resolver), detectadas midiendo
   videos de los últimos 60 días contra la mediana y el promedio de su canal.
2. **Respondés ese mail** con `1`, `2` o `3`, o con `tema: ...` (un caso tuyo, con links si querés),
   o con `guion: ...` (tu propio guion). El sistema investiga, verifica con fuentes y arma guion y pauta.
3. **Ritmo: hasta 3 videos por semana.** Podés elegir varias propuestas a la vez (`1 y 3`).
4. **Te llega el guion para aprobar** (Etapa 4), con link al **guion completo en texto** (`guion.txt`). Lo corregís
   y respondés `guion:` pegando tu versión (sin borrar las marcas `[id]`), o `cambios: ...`, o `aprobar`. Se escribe por bloques con estructura fija: gancho (30-45 s) →
   contexto → primer giro → segundo giro/resolución → desenlace y cierre seco, ~300-350 palabras por bloque,
   sin relleno y con imagen, agregado y sonido por escena. Incluye: título, alternativa A/B, miniatura, guion y pauta de agregados.
   Respondés `aprobar` o `cambios: ...`.
4. **Se produce el video.** Si la cuota gratis de imágenes del día no alcanza, queda en pausa y sigue solo a las 21:25.
5. **Te llega el video para revisar.** Respondés `aprobar` o `cambios: ...`.

**Banco de temas (`temas/banco.yaml`):** las propuestas que no elegís quedan guardadas con un código (B1, B2...).
Cada mail de los lunes muestra las mejores del banco; elegilas con `B2` o `1 y B4`. En el buzón, `banco` lista todas.

**Buzón de temas:** hay un aviso fijo "📮 Buzón de temas": respondé su mail cuando quieras con `tema: ...` o `guion: ...`.
Las producciones van **de a una por vez** (comparten la cuota gratis diaria): si aprobás otra, queda en cola y arranca sola.

Sin esperar al lunes: **Actions → Proponer un tema o guion → Run workflow**, o **Etapa 1 · Propuestas de temas → Run workflow**.
Solo se obedecen los comentarios del dueño del repositorio.

## Reparto del trabajo entre servicios

Cada servicio hace lo que mejor hace y, si falla, su tarea la toma otro (`pl/ia.py`):

| Tarea | Primero | Si falla |
|---|---|---|
| Imágenes 16:9 con personajes fijos | Cloudflare FLUX.2 klein | FLUX.1 schnell → Pexels |
| Verificar cada dato contra las fuentes | Gemini (lee textos largos) | OpenRouter → Groq |
| Revisión editorial del guion (otra mirada) | OpenRouter | Groq → Gemini |
| Prompts de imagen precisos de época | Groq (rápido) | Gemini → OpenRouter |
| Control visual de cada imagen (manos, anacronismos, texto) | Gemini | OpenRouter |
| Control de pronunciación de la voz | Groq Whisper | — |
| Títulos y miniaturas para prueba A/B | Groq | Gemini → OpenRouter |
| Voz | edge-tts | — |

No se rotan cuentas del mismo servicio para estirar cupos gratis: viola los términos y arriesga las cuentas.
Los modelos se cambian sin tocar código con las variables `PL_GEMINI_MODELO`, `PL_GROQ_MODELO` y
`PL_OPENROUTER_MODELO` (Settings → Secrets and variables → Actions → Variables).

Para comprobar las claves: **Actions → Probar claves y servicios → Run workflow**.

## Producir una prueba

Pestaña **Actions** → **Producir prueba** → **Run workflow**.

## Claves necesarias (Settings → Secrets and variables → Actions)

| Secreto | Para qué |
|---|---|
| `CLOUDFLARE_ACCOUNT_ID` | Generación de imágenes |
| `CLOUDFLARE_API_TOKEN` | Generación de imágenes (permiso *Workers AI*) |
| `PEXELS_API_KEY` | Respaldo de imágenes (opcional) |
| `GEMINI_API_KEY` | Verificación de datos y control visual |
| `GROQ_API_KEY` | Prompts, títulos y control de pronunciación |
| `OPENROUTER_API_KEY` | Respaldo de texto |
| `YOUTUBE_API_KEY` | Etapa 1: búsqueda de outliers en YouTube |

La voz no necesita clave.

## Probar en una computadora

```
pip install -r requirements.txt && python -m playwright install chromium
python -m pl.producir episodios/grafton/gancho.yaml --salida salida --sin-red
```

`--sin-red` usa imágenes de reemplazo y voz muda, para probar el montaje sin conexión.
