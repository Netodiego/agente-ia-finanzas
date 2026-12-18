"""
Ciclo del agente: RAZONAR → ACTUAR → OBSERVAR, con límite de iteraciones.

1. Se envía al modelo el historial + la lista de herramientas (tool calling).
2. Si el modelo pide herramientas, el código las ejecuta TAL CUAL las pidió
   (no hay ningún if sobre el texto del usuario) y le devuelve los resultados.
3. El modelo decide el siguiente paso: otra herramienta o la respuesta final.
4. Si se llega a MAX_ITERACIONES se corta el ciclo para evitar bucles.

Cada paso queda en la traza (consola + archivo logs/traza_AAAAMMDD.log).
"""
import json
import logging
import time
from datetime import date, datetime

import config
from prompts import PROMPTS
from tools import TOOLS_SCHEMA, ejecutar_herramienta

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MAX_MENSAJES_MEMORIA = 40  # memoria de conversación (se recorta en un mensaje de usuario)

# Colores ANSI para la traza en consola
AZUL, VERDE, AMARILLO, ROJO, GRIS, FIN = "\033[94m", "\033[92m", "\033[93m", "\033[91m", "\033[90m", "\033[0m"


def crear_logger(nombre_archivo: str | None = None) -> logging.Logger:
    nombre_archivo = nombre_archivo or f"traza_{datetime.now():%Y%m%d}.log"
    logger = logging.getLogger(f"agente.{nombre_archivo}")
    if not logger.handlers:
        manejador = logging.FileHandler(config.LOG_DIR / nombre_archivo, encoding="utf-8")
        manejador.setFormatter(logging.Formatter("%(asctime)s | %(message)s", "%Y-%m-%d %H:%M:%S"))
        logger.addHandler(manejador)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def _corto(obj, limite=400) -> str:
    texto = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return texto if len(texto) <= limite else texto[:limite] + "…"


class AgenteFinanzas:
    def __init__(self, version_prompt="mejorado", modelo=None, proveedor=None, temperatura=None,
                 max_iteraciones=None, cliente=None, mostrar_traza=True, archivo_log=None):
        self.version_prompt = version_prompt
        self.prompt_sistema = PROMPTS[version_prompt]
        self.modelo = modelo or config.MODELO
        self.proveedor = proveedor or config.PROVEEDOR
        self.temperatura = config.TEMPERATURA if temperatura is None else temperatura
        self.max_iteraciones = max_iteraciones or config.MAX_ITERACIONES
        self.cliente = cliente or config.crear_cliente(self.proveedor)
        self.mostrar_traza = mostrar_traza
        self.log = crear_logger(archivo_log)
        self.reiniciar()

    # -------------------------------------------------------------- memoria
    def _mensaje_sistema(self) -> dict:
        hoy = date.today()
        contexto = f"\n\n[Contexto] Fecha de hoy: {hoy.isoformat()} ({DIAS[hoy.weekday()]})."
        return {"role": "system", "content": self.prompt_sistema + contexto}

    def reiniciar(self):
        """Borra la memoria de conversación (los datos de la BD NO se tocan)."""
        self.mensajes = [self._mensaje_sistema()]

    def _recortar_memoria(self):
        if len(self.mensajes) <= MAX_MENSAJES_MEMORIA:
            return
        resto = self.mensajes[-MAX_MENSAJES_MEMORIA:]
        while resto and resto[0]["role"] != "user":  # no cortar entre una llamada y su resultado
            resto.pop(0)
        self.mensajes = [self.mensajes[0]] + resto

    # -------------------------------------------------------------- traza
    def _traza(self, texto_consola: str, texto_log: str):
        self.log.info(texto_log)
        if self.mostrar_traza:
            print(texto_consola)

    # -------------------------------------------------------------- llamada al modelo
    def _llamar_modelo(self):
        intentos = 0
        while True:
            try:
                return self.cliente.chat.completions.create(
                    model=self.modelo, messages=self.mensajes, tools=TOOLS_SCHEMA,
                    tool_choice="auto", temperature=self.temperatura)
            except Exception as e:
                # Algunos modelos generan a veces una llamada mal formada (Groq: tool_use_failed).
                if "tool_use_failed" in str(e) and intentos < 1:
                    intentos += 1
                    self._traza(f"{ROJO}   ⚠ llamada mal formada del modelo, reintentando…{FIN}",
                                f"ERROR modelo (reintento): {_corto(str(e), 300)}")
                    continue
                raise

    # -------------------------------------------------------------- ciclo del agente
    def chat(self, texto_usuario: str) -> dict:
        inicio = time.perf_counter()
        indice_turno = len(self.mensajes)
        self.mensajes.append({"role": "user", "content": texto_usuario})
        self._traza(f"{GRIS}──────── usuario: {texto_usuario}{FIN}",
                    f"[{self.version_prompt}|{self.modelo}] USUARIO: {texto_usuario}")

        llamadas, tokens, graficos = [], {"entrada": 0, "salida": 0, "total": 0}, []
        respuesta, limite_alcanzado = None, False

        for paso in range(1, self.max_iteraciones + 1):
            try:
                resp = self._llamar_modelo()
            except Exception as e:
                respuesta = f"⚠️ No pude comunicarme con el modelo: {type(e).__name__}. Intenta de nuevo."
                self._traza(f"{ROJO}[paso {paso}] error de API: {_corto(str(e), 200)}{FIN}",
                            f"PASO {paso} | ERROR API: {_corto(str(e), 500)}")
                del self.mensajes[indice_turno:]  # no guardar en memoria un turno incompleto
                break

            if resp.usage:
                tokens["entrada"] += resp.usage.prompt_tokens or 0
                tokens["salida"] += resp.usage.completion_tokens or 0
                tokens["total"] += resp.usage.total_tokens or 0
            mensaje = resp.choices[0].message

            # ---- el modelo decidió usar herramientas
            if mensaje.tool_calls:
                self.mensajes.append({
                    "role": "assistant", "content": mensaje.content or "",
                    "tool_calls": [{"id": tc.id, "type": "function",
                                    "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                                   for tc in mensaje.tool_calls]})
                for tc in mensaje.tool_calls:
                    nombre = tc.function.name
                    try:
                        argumentos = json.loads(tc.function.arguments or "{}")
                        resultado = ejecutar_herramienta(nombre, argumentos)
                    except json.JSONDecodeError:
                        argumentos = tc.function.arguments
                        resultado = {"ok": False, "error": "Los argumentos no son un JSON válido."}
                    if resultado.get("ruta_grafico"):
                        graficos.append(resultado["ruta_grafico"])
                    llamadas.append({"paso": paso, "herramienta": nombre, "argumentos": argumentos,
                                     "resultado": resultado})
                    color = VERDE if resultado.get("ok") else AMARILLO
                    self._traza(
                        f"{AZUL}[paso {paso}] 🧠 el modelo eligió → {nombre}({_corto(argumentos, 200)}){FIN}\n"
                        f"{color}         🔧 resultado: {_corto(resultado, 300)}{FIN}",
                        f"PASO {paso} | HERRAMIENTA: {nombre} | ARGS: {_corto(argumentos, 1000)} | "
                        f"RESULTADO: {_corto(resultado, 1500)}")
                    self.mensajes.append({"role": "tool", "tool_call_id": tc.id,
                                          "content": json.dumps(resultado, ensure_ascii=False, default=str)})
                continue  # vuelve al modelo con los resultados (OBSERVAR)

            # ---- respuesta final
            respuesta = (mensaje.content or "").strip() or "(el modelo no devolvió texto)"
            self.mensajes.append({"role": "assistant", "content": respuesta})
            self._traza(f"{AZUL}[paso {paso}] 🧠 el modelo respondió sin herramientas (fin del ciclo){FIN}",
                        f"PASO {paso} | RESPUESTA FINAL: {_corto(respuesta, 1500)}")
            break
        else:
            limite_alcanzado = True
            respuesta = (f"⚠️ Alcancé el límite de {self.max_iteraciones} pasos sin terminar. "
                         "¿Puedes dividir la petición en partes más simples?")
            self.mensajes.append({"role": "assistant", "content": respuesta})
            self._traza(f"{ROJO}⛔ límite de {self.max_iteraciones} iteraciones alcanzado{FIN}",
                        f"LIMITE DE ITERACIONES ({self.max_iteraciones}) ALCANZADO")

        latencia = round(time.perf_counter() - inicio, 2)
        pasos = paso
        self._traza(f"{GRIS}         ⏱ {latencia}s · {pasos} pasos · {tokens['total']} tokens{FIN}",
                    f"FIN TURNO | latencia={latencia}s pasos={pasos} tokens={tokens['total']}")
        self._recortar_memoria()
        return {"respuesta": respuesta, "llamadas": llamadas, "pasos": pasos, "tokens": tokens,
                "latencia": latencia, "graficos": graficos, "limite_alcanzado": limite_alcanzado}
