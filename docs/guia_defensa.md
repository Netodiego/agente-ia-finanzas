# Guía para la defensa en vivo (10–15 min)

## Reparto entre integrantes

Cada integrante debe poder explicar su parte **y** contestar lo básico de la otra, porque el docente puede preguntarle cualquier cosa a cualquiera.

| Integrante | Qué explica | Archivos que debe dominar |
|---|---|---|
| **1 · Implementación** | Ciclo del agente, tool calling, herramientas, validaciones, persistencia, traza | `agent.py`, `tools.py`, `db.py` |
| **2 · Prompts y evaluación** | Prompt base y mejorado, las 7 técnicas, casos de prueba, métricas y análisis | `prompts.py`, `casos_prueba.json`, `evaluar.py`, `resultados/reporte.md` |

En un trío, el tercer integrante toma la interfaz (Streamlit), los extras (CSV, gráfico, confirmación) y el diagrama.

## Guion

| Tiempo | Qué hacer | Quién |
|---|---|---|
| 0:00–1:00 | Mostrar el diagrama (`docs/diagrama_arquitectura.png`): usuario → memoria → LLM decide → ejecuta herramienta → resultado vuelve al modelo → repite hasta responder, con máximo 6 pasos | 1 |
| 1:00–5:00 | Demo en consola o Streamlit con la traza visible: petición compuesta, corrección con "corrígelo" (memoria), monto negativo (validación), "borra el último gasto" (confirmación), gráfico | 1 |
| 5:00–5:30 | Cerrar la app, volver a abrirla y preguntar el saldo (persistencia) | 1 |
| 5:30–9:00 | Pruebas de los pares: dejar que escriban ellos | ambos |
| 9:00–12:00 | Mostrar los dos prompts lado a lado, las técnicas y la tabla comparativa con el gráfico; explicar qué mejoró y qué falla todavía | 2 |
| 12:00–15:00 | Preguntas | ambos |

**Antes de entrar:** probar la conexión con el modelo, dejar abierto `prompts.py`, `resultados/reporte.md`, `resultados/comparacion_metricas.png` y el diagrama. Empezar la demo con una base que ya tenga algunos datos (sueldo y presupuestos) para que la petición compuesta muestre alertas.

## Preguntas probables y cómo responderlas

**¿Qué pasa en el código entre que el modelo pide una herramienta y responde?**
El modelo devuelve `tool_calls` con el nombre y los argumentos en JSON. `agent.py` los convierte a diccionario, llama `ejecutar_herramienta(nombre, argumentos)`, guarda en el historial el mensaje del asistente con sus `tool_calls` y luego un mensaje `role: "tool"` con el resultado y el mismo `tool_call_id`. Después vuelve a llamar al modelo con todo el historial. Si el modelo ya no pide herramientas, su texto es la respuesta final.

**¿Dónde está la prueba de que no hay un `if` que elija la herramienta?**
En `agent.py` no hay ninguna condición sobre el texto del usuario. Se envía la lista `TOOLS_SCHEMA` con `tool_choice="auto"` y se ejecuta exactamente la herramienta que nombra el modelo. La traza muestra "el modelo eligió → …".

**¿Qué ocurre si la herramienta falla?**
Las herramientas nunca lanzan excepciones hacia el ciclo: devuelven `{"ok": false, "error": "mensaje claro"}`. Ese error vuelve al modelo como observación, y el modelo se lo explica al usuario o corrige los argumentos. Si falla la API, el turno se descarta de la memoria y se muestra un aviso.

**¿Para qué sirve el límite de iteraciones?**
Para que el agente no entre en un bucle (por ejemplo, llamar a la misma herramienta una y otra vez). Al llegar a 6 se corta y se le pide al usuario dividir la petición.

**¿Cómo calcularon la precisión en selección de herramientas?**
Para cada caso definimos las herramientas esperadas y las permitidas (por ejemplo, `listar_movimientos` está permitida antes de editar). Precisión = llamadas a herramientas esperadas o permitidas / total de llamadas, sumando todos los casos.

**¿Cómo detectan alucinaciones?**
De forma automática con dos reglas: (1) la respuesta dice "registré", "eliminé", "guardé"… pero ninguna herramienta de escritura devolvió `ok: true`; (2) el caso exigía no tocar la base de datos y el agente escribió algo (inventó datos). Los casos marcados los revisamos a mano en la traza.

**¿Por qué el agente eligió esa herramienta y no otra?**
Por la descripción de la herramienta, que también es un prompt. Por ejemplo, la de `estado_presupuesto` dice "úsala para responder '¿voy bien con mi presupuesto?'", y la de `registrar_movimiento` dice "llama una vez por cada gasto".

**¿Qué técnica tuvo más impacto?** → Contestar con los datos de su tabla (ver abajo).

**¿Cómo funciona la memoria?**
Toda la conversación (usuario, llamadas a herramientas y resultados) se guarda en `self.mensajes` y se envía en cada llamada. Por eso, ante "corrígelo", el modelo ve el id del movimiento en el resultado anterior. Se recorta a los últimos 40 mensajes para no gastar demasiados tokens.

## Análisis de resultados (llenar con los datos reales de `resultados/reporte.md`)

**1. Tabla comparativa:** pegar aquí `resultados/tabla_comparativa.md`.

**2. Qué técnica produjo cada mejora.** Para cada caso que pasó de FALLO (base) a ÉXITO (mejorado), anotar qué técnica lo explica. Guía de lo que suele pasar:

| Si mejoró en… | Normalmente se debe a… |
|---|---|
| Casos ambiguos (A1–A4): el base inventa la categoría "otros" o borra sin preguntar | T6 reglas ante ambigüedad + T3 el ejemplo "Gasté 20" |
| Fuera de alcance (I3–I5): el base escribe el poema o registra la "transferencia" como gasto | T2 alcance delimitado (SÍ / NO) + T1 rol |
| Compuestos (C1–C6): el base hace una sola acción o calcula el saldo "de memoria" | T4 paso a paso + T3 ejemplo compuesto |
| Inválidos (I1, I2): el base dice "registrado" aunque la herramienta falló | T7 "nunca afirmes una acción sin ok: true" |
| Menos alucinaciones | T7 + T6 |

**3. Costo de la mejora.** El prompt mejorado es más largo, así que se esperan **más tokens por caso** y quizá un poco más de latencia. Es válido que pierda en esas métricas: explíquenlo como un costo a cambio de más éxito.

**4. Fallos que persisten.** Anotar los casos que siguen en FALLO con el prompt mejorado y por qué (miren la traza), y qué cambiarían. Ideas: un ejemplo few-shot más para ese tipo de caso, una descripción más precisa de la herramienta o bajar la temperatura a 0.

**5. Limitación del método.** El veredicto y la detección de alucinaciones son automáticos (patrones en la respuesta + estado de la base). Los casos dudosos se revisaron a mano en la traza. Con temperatura 0.2 los resultados pueden variar un poco entre corridas.
