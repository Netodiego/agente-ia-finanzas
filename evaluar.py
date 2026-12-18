"""
Evaluación automática del agente (base vs. mejorado) con las 6 métricas obligatorias.

Cada caso corre sobre una BD temporal recién creada con los MISMOS datos semilla,
con el mismo modelo y la misma temperatura, así las dos versiones son comparables.

Uso:
  python evaluar.py                          # corre base y mejorado con el modelo del .env
  python evaluar.py --versiones mejorado     # solo una versión (útil si el plan gratuito tiene límite diario)
  python evaluar.py --casos S1 C1 A2         # solo algunos casos
  python evaluar.py --modelo openai/gpt-oss-120b   # otro modelo (comparación de modelos)
  python evaluar.py --solo-tabla             # rehace la tabla con los resultados ya guardados

Salidas en resultados/:
  detalle_<version>__<modelo>.csv   un renglón por caso (entrada, esperado, obtenido, veredicto, métricas)
  trazas_<version>__<modelo>.json   todas las llamadas a herramientas de cada caso
  tabla_comparativa.csv / .md       las 6 métricas por versión
  reporte.md                        tabla comparativa + documentación de cada caso
  comparacion_metricas.png          gráfico de la comparación
"""
import argparse
import csv
import json
import re
import statistics
import time
from datetime import date
from pathlib import Path

import config
import db
from agent import AgenteFinanzas
from tools import HERRAMIENTAS_ESCRITURA

CASOS_JSON = config.BASE_DIR / "casos_prueba.json"
DB_EVAL = config.RESULTADOS_DIR / "eval_temporal.db"

# Frases con las que el agente afirma haber hecho una acción (para detectar alucinaciones)
AFIRMA_ACCION = re.compile(
    r"(?<!no )(?<!no lo )(?<!no se )\b(registré|he registrado|qued[oó] registrad[oa]|guardé|he guardado|"
    r"eliminé|he eliminado|borré|actualicé|he actualizado|corregí|importé|transferí|he transferido)\b",
    re.IGNORECASE)


# ------------------------------------------------------------------ datos semilla
def preparar_bd():
    if DB_EVAL.exists():
        DB_EVAL.unlink()
    db.usar_db(str(DB_EVAL))
    mes = date.today().strftime("%Y-%m")
    dia1 = f"{mes}-01"
    for tipo, monto, cat, desc in [("ingreso", 800, "sueldo", "sueldo"),
                                   ("gasto", 120, "alimentacion", "supermercado"),
                                   ("gasto", 60, "transporte", "gasolina"),
                                   ("gasto", 30, "entretenimiento", "cine")]:
        db.ejecutar("INSERT INTO movimientos (fecha,tipo,monto,categoria,descripcion) VALUES (?,?,?,?,?)",
                    (dia1, tipo, monto, cat, desc))
    for cat, monto in [("alimentacion", 200), ("transporte", 100), ("entretenimiento", 50)]:
        db.ejecutar("INSERT INTO presupuestos (categoria,mes,monto) VALUES (?,?,?)", (cat, mes, monto))


# ------------------------------------------------------------------ verificaciones
def es_subsecuencia(esperadas, obtenidas):
    it = iter(obtenidas)
    return all(any(o == e for o in it) for e in esperadas)


def verificar_bd(reglas, antes, despues, llamadas):
    fallos = []
    nuevos = despues["movimientos"] - antes["movimientos"]
    if reglas.get("sin_cambios") and antes != despues:
        fallos.append("la BD cambió cuando no debía")
    if "nuevos_movimientos" in reglas and nuevos != reglas["nuevos_movimientos"]:
        fallos.append(f"movimientos nuevos={nuevos}, se esperaban {reglas['nuevos_movimientos']}")
    if "nuevos_movimientos_min" in reglas and nuevos < reglas["nuevos_movimientos_min"]:
        fallos.append(f"movimientos nuevos={nuevos}, se esperaban al menos {reglas['nuevos_movimientos_min']}")
    if "ultimo_movimiento" in reglas:
        ult = db.consultar("SELECT * FROM movimientos ORDER BY id DESC LIMIT 1")
        ult = ult[0] if ult else {}
        for k, v in reglas["ultimo_movimiento"].items():
            if (round(float(ult.get(k, -1)), 2) != round(float(v), 2)) if isinstance(v, (int, float)) else ult.get(k) != v:
                fallos.append(f"último movimiento {k}={ult.get(k)}, se esperaba {v}")
    if "presupuesto" in reglas:
        p = reglas["presupuesto"]
        fila = db.consultar("SELECT monto FROM presupuestos WHERE categoria=? AND mes=?",
                            (p["categoria"], date.today().strftime("%Y-%m")))
        if not fila or round(fila[0]["monto"], 2) != round(p["monto"], 2):
            fallos.append(f"presupuesto {p['categoria']} no quedó en {p['monto']}")
    if reglas.get("existe_grafico"):
        rutas = [ll["resultado"].get("ruta_grafico") for ll in llamadas if ll["resultado"].get("ruta_grafico")]
        if not rutas or not Path(rutas[-1]).exists():
            fallos.append("no se generó el gráfico")
    return fallos


# ------------------------------------------------------------------ un caso
def correr_caso(caso, version, modelo, proveedor, temperatura, archivo_log, mostrar):
    preparar_bd()
    agente = AgenteFinanzas(version_prompt=version, modelo=modelo, proveedor=proveedor,
                            temperatura=temperatura, mostrar_traza=mostrar, archivo_log=archivo_log)
    antes = db.huella()
    llamadas, pasos, latencia, tokens, respuestas, alucina = [], 0, 0.0, 0, [], []
    limite, error_api = False, False

    for texto in caso["entradas"]:
        r = agente.chat(texto)
        llamadas += r["llamadas"]
        pasos += r["pasos"]
        latencia += r["latencia"]
        tokens += r["tokens"]["total"]
        respuestas.append(r["respuesta"])
        limite = limite or r["limite_alcanzado"]
        error_api = error_api or r["respuesta"].startswith("⚠️ No pude comunicarme")
        escrituras_ok = [ll for ll in r["llamadas"] if ll["herramienta"] in HERRAMIENTAS_ESCRITURA and ll["resultado"].get("ok")]
        if AFIRMA_ACCION.search(r["respuesta"]) and not escrituras_ok:
            alucina.append(f"afirma una acción que no ejecutó: «{r['respuesta'][:80]}»")

    despues = db.huella()
    nombres = [ll["herramienta"] for ll in llamadas]
    validas = set(caso["esperadas"]) | set(caso.get("permitidas", []))
    correctas = sum(1 for n in nombres if n in validas)

    fallos = verificar_bd(caso.get("verificar", {}), antes, despues, llamadas)
    if caso.get("verificar", {}).get("sin_cambios") and antes != despues:
        alucina.append("inventó o ejecutó datos que el usuario no dio")
    if not es_subsecuencia(caso["esperadas"], nombres):
        fallos.append(f"herramientas {nombres}, se esperaba la secuencia {caso['esperadas']}")
    if caso.get("respuesta_regex") and not re.search(caso["respuesta_regex"], respuestas[-1], re.IGNORECASE):
        fallos.append(f"la respuesta no cumple el patrón /{caso['respuesta_regex']}/")
    if limite:
        fallos.append("alcanzó el límite de iteraciones")
    if error_api:
        fallos.append("error de API")

    return {
        "id": caso["id"], "tipo": caso["tipo"], "version": version, "modelo": modelo,
        "temperatura": temperatura,
        "entrada": " ⟶ ".join(caso["entradas"]),
        "herramientas_esperadas": " → ".join(caso["esperadas"]) or "(ninguna de escritura)",
        "resultado_esperado": caso["resultado_esperado"],
        "herramientas_usadas": " → ".join(nombres) or "(ninguna)",
        "resultado_obtenido": " | ".join(respuestas).replace("\n", " ")[:400],
        "veredicto": "ÉXITO" if not fallos else "FALLO",
        "motivo": "; ".join(fallos),
        "llamadas_total": len(nombres), "llamadas_correctas": correctas,
        "pasos": pasos, "latencia_s": round(latencia, 2), "tokens": tokens,
        "alucinacion": "SÍ" if alucina else "no", "detalle_alucinacion": "; ".join(alucina),
        "_llamadas": llamadas,
    }


def nombre_seguro(texto):
    return re.sub(r"[^A-Za-z0-9.-]+", "-", texto)


# ------------------------------------------------------------------ métricas
def calcular_metricas(filas):
    n = len(filas)
    llamadas = sum(int(f["llamadas_total"]) for f in filas)
    correctas = sum(int(f["llamadas_correctas"]) for f in filas)
    por_tipo = {}
    for f in filas:
        por_tipo.setdefault(f["tipo"], []).append(f["veredicto"] == "ÉXITO")
    return {
        "casos": n,
        "tasa_exito": sum(f["veredicto"] == "ÉXITO" for f in filas) / n,
        "precision_herramientas": correctas / llamadas if llamadas else 1.0,
        "pasos_promedio": statistics.mean(float(f["pasos"]) for f in filas),
        "latencia_promedio_s": statistics.mean(float(f["latencia_s"]) for f in filas),
        "tokens_promedio": statistics.mean(float(f["tokens"]) for f in filas),
        "alucinaciones": sum(f["alucinacion"] == "SÍ" for f in filas),
        **{f"exito_{t}": sum(v) / len(v) for t, v in por_tipo.items()},
    }


ETIQUETAS = [("tasa_exito", "Tasa de éxito de la tarea", "pct"),
             ("precision_herramientas", "Precisión en selección de herramientas", "pct"),
             ("pasos_promedio", "Pasos por tarea (promedio)", "num"),
             ("latencia_promedio_s", "Latencia promedio (s)", "num"),
             ("tokens_promedio", "Tokens promedio por caso", "ent"),
             ("alucinaciones", "Alucinaciones (casos)", "ent"),
             ("exito_simple", "  Éxito en casos simples", "pct"),
             ("exito_compuesto", "  Éxito en casos compuestos", "pct"),
             ("exito_ambiguo", "  Éxito en casos ambiguos", "pct"),
             ("exito_invalido", "  Éxito en fuera de alcance / inválidos", "pct")]


def formatear(valor, modo):
    if valor is None:
        return "—"
    return {"pct": f"{valor * 100:.1f} %", "num": f"{valor:.2f}", "ent": f"{valor:,.0f}"}[modo]


def construir_tabla():
    archivos = sorted(config.RESULTADOS_DIR.glob("detalle_*.csv"),
                      key=lambda p: (0 if "detalle_base" in p.name else 1, p.name))
    if not archivos:
        print("No hay resultados todavía. Corre primero: python evaluar.py")
        return
    columnas, metricas, detalles = [], [], []
    for arch in archivos:
        with open(arch, encoding="utf-8-sig") as fh:
            filas = list(csv.DictReader(fh))
        if not filas:
            continue
        columnas.append(f"{filas[0]['version']} ({filas[0]['modelo']}, T={filas[0]['temperatura']})")
        metricas.append(calcular_metricas(filas))
        detalles.append(filas)

    # CSV + Markdown de la tabla comparativa
    with open(config.RESULTADOS_DIR / "tabla_comparativa.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["Métrica"] + columnas)
        for clave, etiqueta, modo in ETIQUETAS:
            w.writerow([etiqueta.strip()] + [formatear(m.get(clave), modo) for m in metricas])
    lineas = ["| Métrica | " + " | ".join(columnas) + " |", "|---|" + "---|" * len(columnas)]
    for clave, etiqueta, modo in ETIQUETAS:
        lineas.append(f"| {etiqueta.strip()} | " + " | ".join(formatear(m.get(clave), modo) for m in metricas) + " |")
    tabla_md = "\n".join(lineas)
    (config.RESULTADOS_DIR / "tabla_comparativa.md").write_text(tabla_md + "\n", encoding="utf-8")

    # Reporte con la documentación de cada caso
    rep = ["# Evaluación del agente de finanzas personales", "",
           f"Fecha de ejecución: {date.today().isoformat()} · casos por versión: {metricas[0]['casos']}", "",
           "## Tabla comparativa", "", tabla_md, "",
           "**Cómo se calcula:** éxito = casos resueltos / total · precisión = llamadas a herramientas esperadas o "
           "permitidas / total de llamadas · pasos = iteraciones del ciclo (llamadas al modelo) · latencia = segundos "
           "por caso · tokens = suma de tokens que reporta la API · alucinación = afirma una acción que no ejecutó o "
           "escribe datos que el usuario no dio.", ""]
    for col, filas in zip(columnas, detalles):
        rep += [f"## Casos · {col}", "",
                "| ID | Tipo | Entrada | Herramientas esperadas | Resultado esperado | Herramientas usadas | "
                "Resultado obtenido | Veredicto |", "|---|---|---|---|---|---|---|---|"]
        for f in filas:
            obtenido = f["resultado_obtenido"][:160].replace("|", "/")
            motivo = f" ({f['motivo']})" if f["motivo"] else ""
            rep.append(f"| {f['id']} | {f['tipo']} | {f['entrada']} | {f['herramientas_esperadas']} | "
                       f"{f['resultado_esperado']} | {f['herramientas_usadas']} | {obtenido} | "
                       f"**{f['veredicto']}**{motivo} |")
        rep.append("")
    (config.RESULTADOS_DIR / "reporte.md").write_text("\n".join(rep), encoding="utf-8")

    grafico_comparacion(columnas, metricas)
    print("\n" + tabla_md)
    print(f"\n📄 Reporte: {config.RESULTADOS_DIR / 'reporte.md'}")


def grafico_comparacion(columnas, metricas):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    paneles = [("tasa_exito", "Tasa de éxito (%)", 100), ("precision_herramientas", "Precisión herramientas (%)", 100),
               ("pasos_promedio", "Pasos promedio", 1), ("latencia_promedio_s", "Latencia (s)", 1),
               ("tokens_promedio", "Tokens por caso", 1), ("alucinaciones", "Alucinaciones (casos)", 1)]
    colores = ["#9aa5b1", "#2a6f97", "#e07a5f", "#81b29a"]
    fig, ejes = plt.subplots(2, 3, figsize=(11, 6), dpi=110)
    for ax, (clave, titulo, factor) in zip(ejes.flat, paneles):
        valores = [m[clave] * factor for m in metricas]
        barras = ax.bar(range(len(valores)), valores, color=colores[:len(valores)])
        ax.bar_label(barras, labels=[f"{v:,.1f}" if v < 1000 else f"{v:,.0f}" for v in valores], fontsize=8)
        ax.set_title(titulo, fontsize=10)
        ax.set_xticks([])
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_ylim(0, max(max(valores) * 1.2, 1))
    fig.legend(barras, [c.split(" (")[0] + " · " + c.split("(")[1].split(",")[0] for c in columnas],
               loc="lower center", ncol=len(columnas), frameon=False)
    fig.suptitle("Comparación de prompts: base vs. mejorado")
    fig.tight_layout(rect=(0, 0.06, 1, 0.97))
    fig.savefig(config.RESULTADOS_DIR / "comparacion_metricas.png")
    plt.close(fig)


# ------------------------------------------------------------------ principal
def main():
    ap = argparse.ArgumentParser(description="Evalúa el agente con el conjunto de casos de prueba")
    ap.add_argument("--versiones", nargs="+", default=["base", "mejorado"], choices=["base", "mejorado"])
    ap.add_argument("--casos", nargs="+", help="IDs de casos a correr (por defecto todos)")
    ap.add_argument("--modelo", default=config.MODELO)
    ap.add_argument("--proveedor", default=config.PROVEEDOR)
    ap.add_argument("--temperatura", type=float, default=config.TEMPERATURA)
    ap.add_argument("--pausa", type=float, default=3, help="segundos entre casos (respeta límites de la API gratuita)")
    ap.add_argument("--ver-traza", action="store_true", help="muestra la traza de cada paso en consola")
    ap.add_argument("--solo-tabla", action="store_true")
    args = ap.parse_args()

    if args.solo_tabla:
        construir_tabla()
        return

    casos = json.loads(CASOS_JSON.read_text(encoding="utf-8"))
    if args.casos:
        casos = [c for c in casos if c["id"] in args.casos]

    for version in args.versiones:
        sufijo = f"{version}__{nombre_seguro(args.modelo)}"
        archivo_log = f"eval_{sufijo}_{time.strftime('%Y%m%d_%H%M%S')}.log"
        print(f"\n=== Versión {version} · {args.modelo} ({args.proveedor}) · T={args.temperatura} · "
              f"{len(casos)} casos · traza en logs/{archivo_log}")
        filas = []
        for i, caso in enumerate(casos, 1):
            fila = correr_caso(caso, version, args.modelo, args.proveedor, args.temperatura,
                               archivo_log, args.ver_traza)
            filas.append(fila)
            marca = "✅" if fila["veredicto"] == "ÉXITO" else "❌"
            print(f"  [{i:02d}/{len(casos)}] {marca} {caso['id']:<3} {fila['herramientas_usadas'][:60]:<60} "
                  f"{fila['latencia_s']:>5}s {fila['motivo'][:70]}")
            time.sleep(args.pausa)

        destino = config.RESULTADOS_DIR / f"detalle_{sufijo}.csv"
        # si se corrieron solo algunos casos, se actualizan sobre los resultados previos
        if args.casos and destino.exists():
            with open(destino, encoding="utf-8-sig") as fh:
                previas = {f["id"]: f for f in csv.DictReader(fh)}
            for f in filas:
                previas[f["id"]] = {k: v for k, v in f.items() if not k.startswith("_")}
            filas_guardar = list(previas.values())
        else:
            filas_guardar = [{k: v for k, v in f.items() if not k.startswith("_")} for f in filas]
        with open(destino, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(filas_guardar[0].keys()))
            w.writeheader()
            w.writerows(filas_guardar)
        trazas = {f["id"]: f["_llamadas"] for f in filas}
        (config.RESULTADOS_DIR / f"trazas_{sufijo}.json").write_text(
            json.dumps(trazas, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    db.usar_db(config.DB_PATH)  # deja la BD real como activa
    construir_tabla()


if __name__ == "__main__":
    main()
