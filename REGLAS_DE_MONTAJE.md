# Reglas fijas de montaje (videos largos de 8 a 12 minutos o más)

Salen de la auditoría de las pruebas del gancho del Grafton (48 s) y de las 3 escenas con capas (28 s).
No son parches: cada regla está en el código, en la etapa que le corresponde.

## 1. Coherencia visual obligatoria
- Lo que se ve nunca contradice una cifra o una cantidad del guion. Si la voz dice "cinco hombres", la imagen muestra cinco.
  - El guionista pone `personas: N` en cada escena con gente. Si no lo pone, el sistema lo deduce de la narración (`etapas.personas_en`).
  - Las instrucciones de cada imagen piden la cantidad exacta: "EXACTLY 5 people, no more, no fewer". En grupos grandes, "about N, not a crowd".
  - El control de cada imagen cuenta a las personas y la rechaza si no coincide. En ese caso se rehace, o se pasa al modelo grande si es una escena con caras.
- La época, la ropa y los objetos se validan **antes de aprobar la pauta**: `etapas.coherencia_pauta` revisa escena por escena la narración contra la imagen y la época, corrige las instrucciones que contradicen y deja una **nota de chequeo** en cada escena.

## 2. Ritmo y variedad de planos (anti-estática)
- Cada ~5 s cambia la imagen, rotando el tipo de plano: **general o histórico → detalle (manos, objetos, documentos) → contraste** (otro ángulo, escala o luz que subraye el dato).
- Nunca más de unas 110 palabras (~45 s) sin un agregado en pantalla. Cada bloque tiene al menos un mapa, una fecha, una línea de tiempo o un contraste. El sistema lo revisa y lo avisa en el mail del guion.
- Todos los cambios de imagen son fundidos, nunca cortes secos. Dos planos seguidos nunca repiten el mismo movimiento de cámara.
- Micro-movimientos limpios: capas reales con fondo limpio, así no hay deformaciones. Donde no se puede, se usa el mapa de profundidad.

## 3. Diseño sonoro por capas
- Cada escena tiene un ambiente sutil acorde al lugar (mar, viento, lluvia, fuego para talleres y fraguas, interior). Si el guion no lo indica, sale de la atmósfera de la escena.
- El fondo (ambiente y música) queda **siempre al menos 16 dB por debajo de la voz** mientras se habla. El mezclador lo mide y lo corrige.
- Cada cambio de bloque lleva una transición sonora corta: un "aire" que crece y una pausa leve del fondo, sin saturar.

## 4. Pauta escalada a video largo
El mail de cada guion trae la pauta por bloque, y cada fila tiene:
**[Narración] · [Imagen base] · [Agregado en pantalla] · [Ambiente sonoro] · [Nota de chequeo de coherencia]**
