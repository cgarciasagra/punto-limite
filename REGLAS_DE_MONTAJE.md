# REGLAS_DE_MONTAJE.md — Especificación Operativa (Documental / Retención)

## 0. Objetivo del sistema
Producir videos largos (8 a 12+ min) de historias reales (robos, naufragios, desapariciones, crímenes) con **máxima retención** y **cero fallos visuales que rompan la inmersión** (caras cambiadas, manos deformes, texto ilegible o contradicciones con la voz).

**Principio rector:** Este canal usa lenguaje **documental de investigación**, NO actuación cinematográfica generada por IA. La retención se sostiene con **misterio narrativo + archivo real + mapas/datos + atmósferas limpias**.

---

## 1. Orden obligatorio del pipeline (sin parches)
1. **Guion + Clasificación visual (`etapa_guion`):** cada frase o bloque se etiqueta con `tipo_toma`: `ARCHIVO`, `MAPA_DATO`, `OBJETO_ENTORNO` o `SILUETA`.
2. **Validación previa (`coherencia_pauta`):** revisa época, lugar, vestimenta, cantidades y anacronismos **antes** de generar una sola imagen.
3. **Resolución de fuente:** busca primero archivo real libre; solo genera imagen donde no exista material real.
4. **Generación + Sanitización de prompt:** elimina texto, comillas y pedidos de anatomía difícil antes de llamar al modelo de imagen.
5. **QA automático + Fallback:** máximo 2 reintentos antes de sustituir por plano seguro (mapa, archivo o entorno).
6. **Composición tipográfica y 2.5D:** todo texto se dibuja encima en postproducción (FFmpeg/HTML).
7. **Mezcla de audio y validación final:** normalización de voz, *ducking* y verificación de silencios.

---

## 2. Reglas de retención y proporción visual (anti-estática)
Cada video debe respetar esta distribución aproximada para mantener al espectador enganchado sin depender de rostros:
- **60–70% `ARCHIVO` y `MAPA_DATO`:** fotos históricas, diarios, croquis, mapas con ruta/flechas, líneas de tiempo, comparativas y cifras.
- **20–25% `OBJETO_ENTORNO`:** clima, mar, pasillos, bóvedas, herramientas quietas sobre una mesa, barcos a la distancia, luz y sombra.
- **5–15% `SILUETA` o encuadre parcial:** personas de espaldas, en contraluz, a distancia o recortadas, **solo cuando la frase justifica presencia humana**.

### Ritmo de corte
- **Gancho (0–45 s):** abrir con el conflicto o dato más fuerte acompañado de `MAPA_DATO` o `ARCHIVO` de impacto + corte rápido cada 3–5 s.
- **Desarrollo:** cambiar de plano cada **~5–8 s**, o antes si cambia la idea/dato. No cortar un mapa o línea de tiempo a la mitad si el espectador todavía lo está leyendo.
- **Regla de apoyo visual:** nunca más de **45 segundos (~110 palabras)** sin un agregado en pantalla (`MAPA_DATO`, fecha, cifra, flecha o etiqueta de lugar).
- **Transiciones:** fundidos suaves entre tomas; nunca repetir el mismo movimiento de cámara (zoom in / zoom out / paneo) en dos planos contiguos.

---

## 3. Reglas estrictas de imagen (cero rostros rotos, cero manos deformes)

### 3.1 Rostros y continuidad
- **No depender de rostros generados:** no generar primeros planos de caras reales ni forzar el mismo actor en 15 escenas.
- **Casos reales:** la cara de una persona real solo aparece si es una **foto real de archivo con licencia libre**. Nunca inventar el rostro de una persona real.
- **Si la narrativa nombra a un protagonista recurrente sin foto real:** representarlo mediante su **silueta, ropa fija distintiva, objeto asociado o su nombre/rol en pantalla** en el bloque correspondiente.
- **Edades:** si el relato no menciona explícitamente menores de 18 años, toda figura humana es adulta (`adult man/woman`, nunca `boy/youth`).

### 3.2 Anti-manos y anti-anatomía compleja
- **Prohibidos los primeros planos de manos** o manipulaciones finas (contar billetes, girar combinaciones, atar nudos de cerca, escribir).
- **Traducción automática de acción a encuadre seguro:**
  - *"abrieron la bóveda"* → plano de la puerta abierta de la bóveda / interior vacío con linterna / croquis del ingreso.
  - *"remaron días en la tormenta"* → plano general del bote en oleaje oscuro / mapa de la deriva.
  - *"escribió la nota / firmó"* → sobre, papel en blanco o documento de archivo desde ángulo abierto + texto superpuesto en edición.
- **Anti-collage:** prohibidas las grillas, pantallas divididas, viñetas o rostros duplicados.

### 3.3 Cantidades y coherencia con la voz
- **Nunca contradecir una cifra del guion.**
- Si la voz dice un número exacto (`<= 6` personas): intentar composición abierta acotada; si el QA detecta una cantidad distinta después de 2 intentos, **no insistir**: cambiar la toma a `MAPA_DATO` o `OBJETO_ENTORNO` de esa misma escena.
- Si la voz menciona multitudes o grupos grandes: usar planos generales lejanos o siluetas parciales.

### 3.4 Estética única por video
- Mantener una sola dirección de arte cerrada para todas las imágenes generadas del episodio (ej. *editorial oscuro / pintura al óleo cinematográfica / grabado histórico sobrio*).
- No mezclar hiperrealismo fotográfico con ilustración dentro del mismo bloque de reconstrucción.
- **Estética por defecto:** ilustración editorial oscura tipo óleo sobrio (`montaje.ESTILO`). Un episodio puede fijar otra con `estetica:` en su guion; nunca se mezcla dentro del episodio. Las fotos reales (archivo o del dueño) quedan como fotos.

---

## 4. Texto en pantalla (regla única, sin contradicciones)
- **0 texto dentro de la imagen generada:** el modelo de imagen **nunca** escribe carteles, diarios, patentes, nombres de instituciones (`Banco Río`, `Policía`, `Gendarmería`), comillas ni palabras en MAYÚSCULAS.
- **Sanitización previa al prompt:** antes de enviar cada prompt al generador, eliminar todo texto entre comillas, nombres propios institucionales y pedidos de letreros.
- **Todo texto visible va en postproducción:** fechas, nombres, lugares, apodos, cifras y citas se superponen en edición con tipografía limpia, legible y 100% en español.
- **Control OCR:** actúa como red de seguridad; si detecta texto basura o palabras en inglés quemadas en la imagen, la descarta.

---

## 5. Capas 2.5D y movimiento
- Antes de aplicar paralaje 2.5D, validar bordes y recortes.
- Si hay bordes negros, fantasmas, duplicaciones o distorsión, **desactivar 2.5D** y usar zoom/paneo limpio (Ken Burns suave).

---

## 6. Audio y mezcla (umbral único)
- Cada escena tiene ambiente sutil acorde al lugar (mar, viento, lluvia, fuego, interior silencioso).
- **Regla única de volumen:** música y ambiente siempre entre **-14 dB y -20 dB por debajo de la voz** mientras hay locución (se escucha la música sin tapar la voz). El mezclador mide y corrige automáticamente: si el fondo queda más alto lo baja, y si queda más bajo lo sube a -17 dB.
- En cambios de bloque: transición sonora corta (aire suave o pausa breve de fondo) sin saturar.
- **Control de voz:** medir cada segmento cortado; si queda mudo o truncado, regenerar automáticamente.

---

## 7. Presupuesto de reintentos y fallback (nunca bloquear el render)
1. **Intento 1:** prompt sanitizado con `tipo_toma` asignado.
2. **Intento 2 (si falla QA):** agregar el motivo exacto del fallo (ej. "texto detectado", "cantidad incorrecta", "mano deforme").
3. **Fallback obligatorio:** si falla 2 veces, **no usar la imagen rota**. Sustituir por una toma segura de la misma escena (`ARCHIVO`, `MAPA_DATO` o `OBJETO_ENTORNO`) y marcar `⚠️` en el reporte.

---

## 8. Formato de salida (pauta y reporte de revisión)
Al inicio de cada entrega de guion/video, incluir un resumen de **Control automático**:
- `✅` Escenas aprobadas
- `⚠️` Escenas reemplazadas por fallback
- `❌` Escenas que requieren revisión manual (indicando ID y motivo)

Cada fila de la pauta por bloque debe incluir:
`[Narración] · [tipo_toma: ARCHIVO | MAPA_DATO | OBJETO_ENTORNO | SILUETA] · [Prompt limpio / Fuente] · [Overlay de texto en edición] · [Ambiente sonoro] · [Nota de coherencia]`

---

## 9. Dónde vive cada regla en el código
- `pl/montaje.py`: clasificación por `tipo_toma`, pedido único corto y en positivo, estética, proporción mínima de datos, respaldo de cada toma.
- `pl/cuadros.py`: tomas `MAPA_DATO` dibujadas por el sistema (cifra, fecha, ficha, cita, línea de tiempo, expediente, mapa real de OpenStreetMap).
- `pl/imagenes.py` → `sin_rotulos`: sanitización del pedido antes del modelo.
- `pl/producir.py` → `_imagen_documental`: QA (control visual + OCR), segundo intento con el motivo, y cuadro de respaldo.
- `pl/lectura.py`: OCR. `pl/audio.py`: regla de volumen. `control_final` y `guion_grafico`: reporte ✅ / ⚠️ / ❌ y hojas de revisión.
