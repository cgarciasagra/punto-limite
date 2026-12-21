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

## Reglas generales de imagen (todos los videos)

1. **Coherencia con el relato.** Ninguna imagen contradice lo que dice la voz:
   - **Cantidades:** si dice cinco hombres, se ven exactamente cinco. El control visual rechaza cualquier otra cantidad.
   - **Edades:** si el relato no nombra chicos ni da una edad menor de 18, todas las personas son adultas, en todas las imágenes y en los retratos de referencia. Palabras como "youth" o "boy" pasan a "hombre joven adulto".
   - **Caras:** nada de caras repetidas ni mellizos, y nada de collages ni imágenes partidas.
2. **Retratos de referencia.** Son el molde de todas las caras, así que se revisan antes de usarlos (cantidad, adultos, caras distintas) y se rehacen si fallan. Un retrato de grupo de 5 no se usa en una imagen de 3.
3. **Capas 2.5D.** Antes de usar las capas de una imagen se arma un cuadro de prueba con el movimiento, y la IA de visión lo revisa. Si se notan bordes negros, fantasmas, partes duplicadas o letras raras en el fondo, esa imagen va sin capas.
4. **Casos reales y crímenes.** Primero se usan las imágenes reales del caso, con licencia libre: personas, lugares, documentos, diarios y fotos policiales. Las generadas solo completan donde no existe ninguna real, y nunca inventan la cara de una persona real ni un documento que parezca auténtico. Nada de escenas del crimen, cuerpos, sangre ni armas apuntando.
5. **Protagonistas siempre iguales.** Cada persona con nombre que aparece en más de una escena tiene un retrato de referencia y una vestimenta fija. Toda escena que la nombra la lleva asignada: si el guionista se olvida, el sistema la marca solo. En cada imagen donde se le ve la cara, el reconocimiento facial comprueba que sea la misma persona del retrato, más parecida a ese retrato que a cualquier otro personaje. Si no lo es, la imagen se rehace. Así el espectador sigue el hilo: Vitette es el mismo de principio a fin.

## Controles automáticos (no dependen de nadie)

Cada producción se cuida sola, sin que haga falta corregir a mano:

- **Antes de generar imágenes**, cada prompt se revisa contra reglas fijas y se reescribe si las rompe: nada de manos en primer plano, la ropa de cada protagonista es siempre la de su descripción, todo texto visible en español (POLICÍA, no POLICE) y disfraces sobrios (nada de pelucas exageradas). Si un protagonista no tiene ropa fija, se le asigna una.
- **Director de escena.** Las tomas de cada escena las planifica de una sola vez el modelo más capaz (rol `director`): para cada frase decide qué se ve en concreto (lo abstracto se vuelve objeto: "recursos" → fajos de dólares), quién aparece (solo ids del elenco; si la frase habla de la policía, no aparece ningún ladrón), cuántas personas y qué tiene que verse sí o sí. Un rol que se refiere a un personaje ("el técnico") usa a ese personaje, con su cara y su ropa.
- **Prompts sin rótulos.** Justo antes de pedir cada imagen, el sistema saca del prompt lo que el modelo convertiría en un cartel: nombres de instituciones (Banco Río, Policía, Gendarmería), textos entre comillas, palabras en MAYÚSCULAS y pedidos de letreros. Además, un lector de texto (OCR, sin IA) revisa cada imagen generada y la rechaza si encuentra palabras de cartel.
- **Sin letras generadas.** El modelo de imágenes no escribe nunca (escribe mal). Si la frase nombra algo escrito (un cartel, un apodo, una nota), la imagen sale en blanco y el sistema escribe el texto encima, bien escrito, durante esa toma. El control rechaza cualquier letra en una imagen generada.
- **Nada roto en el video.** Si una imagen no pasa el control ni con los reintentos ni con el modelo grande, no se usa: va otra imagen buena de la misma escena.
- **Guion gráfico.** El aviso de revisión trae hojas con cada imagen y su frase (rojo = no pasó el control, naranja = reemplazada): se revisa todo en dos minutos sin ver el video.
- **Lo que se dice se ve.** Antes de generar, el sistema arma un *glosario visual* del episodio: cada grupo, fuerza, rol, disfraz, vehículo, lugar u objeto que nombra la narración, con cómo se ve de verdad (por ejemplo, Grupo Halcón = uniforme táctico negro, casco y pasamontañas). Cada toma muestra lo que nombra su frase (si dice "francotiradores", se ven francotiradores) y el tipo de plano queda en segundo lugar. Lo que el guion traiga en `glosario_visual:` manda sobre lo automático.
- **Letras exactas.** Si se lee algo (BANCO RÍO, POLICÍA) tiene que estar bien escrito; el control lee cada palabra y rechaza cualquier error ("POLLICA").
- **Reintentos que aprenden.** Si el control rechaza una imagen, el siguiente intento lleva escrito qué estuvo mal; si sigue fallando, se prueba una vez el modelo grande. Lo que igual no pase queda marcado ⚠️ en el aviso.
- **Cada imagen** pasa por el control visual: manos deformes, texto en inglés, ropa distinta a la del personaje o su cara puesta en otra persona → se descarta y se genera otra variante.
- **La voz** de cada escena se mide después de cortarla: si quedó muda, se vuelve a pedir.
- **El sonido final** se mide solo: todas las escenas con narración, música presente y fondo entre 9 y 22 dB bajo la voz (si queda más bajo, se sube; si tapa la voz, se baja).
- **El aviso de revisión** empieza con el "Control automático": ✅ lo que salió bien, ⚠️/❌ lo que no, con las escenas afectadas.
