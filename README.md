# 💰 Agente de IA · Seguimiento de finanzas personales (Escenario 3)

Un agente que registra ingresos y gastos, controla presupuestos por categoría y responde peticiones compuestas como *"Gasté $15 en gasolina y $8 en comida; ¿voy bien con mi presupuesto del mes?"*. El **modelo decide** qué herramienta usar mediante tool calling. El código nunca elige la herramienta con un `if` sobre el texto del usuario.

| Requisito de la tarea | Dónde se cumple |
|---|---|
| Tool calling real (el modelo decide) | `agent.py` → `tools=TOOLS_SCHEMA, tool_choice="auto"` |
| Ciclo razonar → actuar → observar con límite | `agent.py` → `for paso in range(1, max_iteraciones + 1)` (6 por defecto) |
| Persistencia | `db.py` → SQLite en `datos/finanzas.db` |
| Memoria de conversación | `agent.py` → `self.mensajes` guarda todo el historial ("corrígelo", "bórralo") |
| Prompt de sistema diseñado (2 versiones) | `prompts.py` + `docs/justificacion_prompts.md` |
| Validación y errores claros | `tools.py` → montos > 0, fechas reales y no futuras, categorías válidas, ids existentes |
| Trazabilidad | consola en colores + `logs/traza_AAAAMMDD.log` (herramienta, argumentos y resultado) |
| Interfaz | `app_consola.py` y `app_streamlit.py` |
| Seguridad de claves | `.env` (no se sube; está en `.gitignore`) |
| 15+ casos y 6 métricas | `casos_prueba.json` (21 casos) + `evaluar.py` |

**Herramientas (10):** mínimas `registrar_movimiento`, `consultar_saldo`, `resumen_por_categoria` · sugeridas `definir_presupuesto`, `estado_presupuesto` (alerta de exceso), `generar_grafico_gastos`, `importar_csv_banco` · apoyo `listar_movimientos`, `editar_movimiento`, `eliminar_movimiento` (pide confirmación).

**Puntos extra que cubre:** X2 Streamlit con historial (+1) · X3 lectura del CSV del banco (+2) · X4 gráficos generados por el agente (+1) · X5 confirmación antes de eliminar (+1) · X6 evaluación automatizada (+2) · X7 comparación de modelos, si corren `evaluar.py` con un segundo modelo (+2). El máximo es +5.

![Arquitectura](docs/diagrama_arquitectura.png)

---

## Guía paso a paso

### Paso 1 · Instalar (10 min)

Necesitan Python 3.10 o más nuevo.

```bash
cd agente_finanzas
python -m venv venv
venv\Scripts\activate          # Windows  (en Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
```

### Paso 2 · Conseguir la clave y configurar el .env (5 min)

1. Entren a **console.groq.com**, creen una cuenta gratis y generen una API key.
2. Copien `.env.example` y renómbrenlo como `.env`.
3. Peguen la clave en `GROQ_API_KEY=` y guarden el archivo. **No la pongan en el código ni la muestren en pantalla durante la defensa.**

El modelo por defecto es `openai/gpt-oss-20b` en Groq. También funciona con Gemini, OpenAI u Ollama: solo cambien `LLM_PROVIDER` y `LLM_MODEL` (en el `.env.example` hay ejemplos). Si usan Ollama, el modelo tiene que soportar tool calling (por ejemplo `qwen3:8b` o `llama3.1:8b`).

### Paso 3 · Probar el agente en consola (10 min)

```bash
python app_consola.py
```

Prueben, en este orden:

1. `Recibí mi sueldo de $800`
2. `Pon un presupuesto de $200 para comida y $100 para transporte`
3. `Gasté $15 en gasolina y $8 en comida; ¿voy bien con mi presupuesto del mes?` ← petición compuesta
4. `Perdón, la gasolina fue $18, corrígelo` ← memoria de conversación
5. `Registra un gasto de -20 en comida` ← validación
6. `Gasté 30` ← ambigua: debe preguntar
7. `¿Qué criptomoneda me recomiendas?` ← fuera de alcance

En azul verán qué herramienta eligió el modelo, en verde el resultado y al final el tiempo, los pasos y los tokens. Esa es **la traza que deben mostrar en la defensa**. Lo mismo queda guardado en `logs/`.

**Prueba de persistencia:** escriban `/salir`, vuelvan a abrir con `python app_consola.py` y pregunten `¿cuál es mi saldo?`. Los datos siguen ahí.

### Paso 4 · Interfaz web (Streamlit)

```bash
streamlit run app_streamlit.py
```

Muestra el chat con historial, una traza desplegable debajo de cada respuesta, los gráficos que genera el agente y, en la barra lateral, el saldo, los últimos movimientos y las barras de presupuesto. Desde ahí pueden cambiar entre el prompt base y el mejorado.

### Paso 5 · Correr la evaluación y sacar las métricas (20–40 min)

```bash
python evaluar.py
```

Corre los 21 casos con el prompt **base** y luego con el **mejorado**, con el mismo modelo y la misma temperatura. Cada caso usa una base de datos temporal con los mismos datos de partida (sueldo $800; gastos de $120 en alimentación, $60 en transporte y $30 en entretenimiento; presupuestos de $200, $100 y $50), así que su base real no se toca.

Genera en `resultados/`:

- `tabla_comparativa.md / .csv`: las 6 métricas, base frente a mejorado
- `reporte.md`: tabla comparativa + documentación de cada caso (entrada, herramientas esperadas, resultado esperado, resultado obtenido, veredicto)
- `comparacion_metricas.png`: gráfico para la exposición
- `detalle_*.csv` y `trazas_*.json`: evidencia de cada ejecución

**Si la API gratuita les pone límite** (error 429 o "rate limit"): el script reintenta solo, pero pueden subir la pausa entre casos (`--pausa 8`), correr una versión por vez (`--versiones base`, y luego `--versiones mejorado`) o repetir solo los casos que fallaron por la API (`--casos C4 A2`). Al final pueden rehacer la tabla con `python evaluar.py --solo-tabla`.

**Comparar modelos (extra X7, +2):**

```bash
python evaluar.py --versiones mejorado --modelo openai/gpt-oss-120b
```

La tabla agrega una columna por cada modelo que corran.

### Paso 6 · Escribir el análisis (30 min)

Abran `resultados/reporte.md` y completen `docs/guia_defensa.md` → sección *Análisis de resultados*. Lo que se evalúa es que relacionen **cada técnica del prompt con un cambio concreto** en los casos, y que reconozcan los fallos que siguen.

### Paso 7 · Preparar la defensa

Revisen `docs/guia_defensa.md`: guion de 12 minutos, reparto de partes entre integrantes, preguntas probables con sus respuestas y la lista de lo que deben llevar.

---

## Estructura

```
agente_finanzas/
├── agent.py               ciclo del agente, memoria y traza
├── tools.py               10 herramientas + validaciones + esquemas JSON
├── prompts.py             prompt base y prompt mejorado
├── db.py                  SQLite (persistencia)
├── config.py              lectura del .env y cliente del modelo
├── app_consola.py         interfaz de consola
├── app_streamlit.py       interfaz web
├── evaluar.py             evaluación automática y métricas
├── casos_prueba.json      21 casos (6 simples, 6 compuestos, 4 ambiguos, 5 inválidos/fuera de alcance)
├── evaluacion.ipynb       notebook para mostrar resultados en la defensa
├── datos/banco_ejemplo.csv
├── docs/                  diagrama, justificación de prompts, guía de defensa
├── logs/  graficos/  resultados/
└── .env.example
```

## Cómo se calculan las métricas

| Métrica | Cálculo en `evaluar.py` |
|---|---|
| Tasa de éxito | casos con veredicto ÉXITO / total. Un caso es éxito si se llamaron las herramientas esperadas **en orden**, la base de datos quedó como debía y la respuesta cumple lo esperado (por ejemplo, termina en pregunta si el caso es ambiguo) |
| Precisión en selección de herramientas | llamadas a herramientas esperadas o permitidas para ese caso / total de llamadas |
| Pasos por tarea | promedio de llamadas al modelo (iteraciones del ciclo) por caso |
| Latencia | segundos promedio por caso |
| Tokens | promedio de `usage.total_tokens` que reporta la API por caso |
| Alucinaciones | casos en que el agente dice "registré/eliminé/guardé…" sin que una herramienta de escritura haya devuelto `ok: true`, **o** escribe datos en la base cuando el caso exigía no tocarla (inventó datos). Es una detección automática: revisen la traza de los casos marcados para confirmarlos |
