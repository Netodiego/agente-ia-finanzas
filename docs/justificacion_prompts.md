# Prompts de sistema: versión base vs. versión mejorada

Los dos prompts están en `prompts.py`. Ambas versiones se prueban con el **mismo modelo, la misma temperatura (0.2) y las mismas herramientas**. Lo único que cambia es el prompt de sistema. La fecha de hoy la agrega el código a las dos versiones por igual, así que no cuenta como técnica.

## Versión base (2 líneas)

> Eres un asistente de finanzas personales. Usa las herramientas disponibles para ayudar al usuario.

No define alcance ni reglas para los datos que faltan, no da formato ni ejemplos. Sirve como línea de comparación.

## Versión mejorada: 7 técnicas aplicadas

| # | Técnica | Dónde está en el prompt | Por qué la usamos | Casos donde debería notarse |
|---|---|---|---|---|
| T1 | **Definición de rol** | `### ROL`: "Finny", agente de finanzas para Ecuador, dólares | Le da al modelo una identidad y un contexto (moneda, tipo de usuario), así sus respuestas son coherentes y se mantiene en su papel | Todos; sobre todo I3, I4 |
| T2 | **Instrucciones explícitas y delimitadas** | Secciones separadas con `###` (ROL, ALCANCE, CÓMO TRABAJAS, REGLAS, RESTRICCIONES, FORMATO, EJEMPLOS) | Separar en bloques evita que el modelo mezcle reglas y le deja claro qué está permitido y qué no (`SÍ haces` / `NO haces`) | I3, I4, I5 |
| T3 | **Ejemplos few-shot** | `### EJEMPLOS`: una petición compuesta, una incompleta y una fuera de alcance, cada una con su *plan* y su respuesta | Mostrar el comportamiento esperado funciona mejor que describirlo. Los ejemplos **no son iguales** a los casos de prueba, para no "regalar" las respuestas | C1, C2, A2, I3 |
| T4 | **Razonamiento paso a paso** | `### CÓMO TRABAJAS`: 1) identificar todas las intenciones, 2) verificar datos, 3) ordenar escritura → consulta, 4) usar resultados reales | En peticiones compuestas el modelo base suele hacer solo la primera acción u olvidar la consulta final. El plan lo obliga a encadenar | C1–C6 |
| T5 | **Formato de salida estructurado** | `### FORMATO`: máximo 5 líneas, ✅ ⚠️ ❓, montos con `$0.00`, viñetas para resúmenes | Respuestas cortas y uniformes que se leen fácil en la defensa; además bajan los tokens de salida | S2, S3, C3 |
| T6 | **Reglas ante ambigüedad o datos faltantes** | `### REGLAS ANTE DATOS FALTANTES`: monto obligatorio, categoría solo si es evidente, cómo resolver "eso" o "el último", confirmación antes de borrar | Es lo que exige la tarea: *preguntar antes de inventar*. Sin esto, el modelo rellena la categoría con "otros" o inventa montos | A1, A2, A3, A4, C5 |
| T7 | **Restricciones y manejo de errores** | `### RESTRICCIONES`: nunca afirmar una acción sin `"ok": true`, explicar errores con palabras simples, mencionar siempre las alertas | Ataca directamente las **alucinaciones** (decir "registré" cuando la herramienta falló) y hace que el agente comunique bien las validaciones | I1, I2, alertas de presupuesto |

## Cómo justificarlo en la defensa (en una frase cada una)

- **T1 Rol:** "Sin rol, el modelo se comporta como un asistente general; con rol se queda en finanzas."
- **T2 Delimitadores:** "Separar las reglas en bloques evitó que mezclara lo que puede hacer con lo que no."
- **T3 Few-shot:** "Le mostramos cómo se ve una petición compuesta resuelta; así aprende a encadenar sin que tengamos que programar el orden."
- **T4 Paso a paso:** "Le pedimos que primero identifique todas las intenciones; así no se queda en la primera acción."
- **T5 Formato:** "Las respuestas salen cortas y uniformes, y eso también baja los tokens de salida."
- **T6 Ambigüedad:** "Ante 'gasté 45' ahora pregunta en qué fue, en vez de guardarlo como 'otros'."
- **T7 Restricciones:** "Le prohibimos decir que hizo algo si la herramienta no devolvió ok; con eso bajan las alucinaciones."

> Cuando tengan los resultados reales (`resultados/reporte.md`), cambien la columna "Casos donde debería notarse" por lo que **realmente** pasó: qué casos pasaron de FALLO a ÉXITO gracias a cada técnica.
