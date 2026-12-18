"""
Herramientas (funciones) que el modelo puede invocar mediante tool calling.

Mínimas:     registrar_movimiento, consultar_saldo, resumen_por_categoria
Sugeridas:   definir_presupuesto, estado_presupuesto (alerta de exceso),
             generar_grafico_gastos, importar_csv_banco
Apoyo:       listar_movimientos, editar_movimiento, eliminar_movimiento (con confirmación)

Cada herramienta valida sus parámetros y SIEMPRE devuelve un dict con "ok".
Si algo está mal devuelve {"ok": False, "error": "..."} con un mensaje
comprensible para que el agente se lo explique al usuario.
"""
import csv
import json
import unicodedata
from datetime import date, datetime
from pathlib import Path

import config
import db

CATEGORIAS_GASTO = ["alimentacion", "transporte", "vivienda", "servicios", "salud",
                    "educacion", "entretenimiento", "ropa", "otros"]
CATEGORIAS_INGRESO = ["sueldo", "ventas", "otros_ingresos"]
MONTO_MAXIMO = 100_000


# ----------------------------------------------------------------- validaciones
class ErrorValidacion(Exception):
    pass


def _hoy() -> date:
    return date.today()


def _mes_actual() -> str:
    return _hoy().strftime("%Y-%m")


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFD", str(texto).strip().lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").replace(" ", "_")


def _validar_monto(monto) -> float:
    try:
        valor = float(monto)
    except (TypeError, ValueError):
        raise ErrorValidacion(f"El monto '{monto}' no es un número válido.")
    if valor <= 0:
        raise ErrorValidacion("El monto debe ser mayor que 0 (no se aceptan montos negativos ni cero).")
    if valor > MONTO_MAXIMO:
        raise ErrorValidacion(f"El monto supera el máximo permitido (${MONTO_MAXIMO:,.0f}). Verifica la cifra.")
    return round(valor, 2)


def _validar_fecha(fecha) -> str:
    if fecha in (None, "", "hoy"):
        return _hoy().isoformat()
    try:
        f = datetime.strptime(str(fecha), "%Y-%m-%d").date()
    except ValueError:
        raise ErrorValidacion(f"La fecha '{fecha}' no existe o no tiene el formato AAAA-MM-DD.")
    if f > _hoy():
        raise ErrorValidacion(f"La fecha {f.isoformat()} está en el futuro; solo se registran movimientos ya realizados.")
    if f.year < 2000:
        raise ErrorValidacion("La fecha es demasiado antigua (antes del año 2000).")
    return f.isoformat()


def _validar_mes(mes) -> str:
    if mes in (None, "", "actual"):
        return _mes_actual()
    try:
        return datetime.strptime(str(mes), "%Y-%m").strftime("%Y-%m")
    except ValueError:
        raise ErrorValidacion(f"El mes '{mes}' no es válido. Usa el formato AAAA-MM (ej. 2026-12).")


def _validar_tipo(tipo) -> str:
    t = _normalizar(tipo or "")
    if t not in ("ingreso", "gasto"):
        raise ErrorValidacion("El tipo debe ser 'ingreso' o 'gasto'.")
    return t


def _validar_categoria(categoria, tipo: str) -> str:
    c = _normalizar(categoria or "")
    validas = CATEGORIAS_GASTO if tipo == "gasto" else CATEGORIAS_INGRESO
    if c not in validas:
        raise ErrorValidacion(f"La categoría '{categoria}' no es válida para un {tipo}. Opciones: {', '.join(validas)}.")
    return c


def _validar_id(id_mov) -> dict:
    try:
        id_mov = int(id_mov)
    except (TypeError, ValueError):
        raise ErrorValidacion(f"El id '{id_mov}' no es válido.")
    filas = db.consultar("SELECT * FROM movimientos WHERE id = ?", (id_mov,))
    if not filas:
        raise ErrorValidacion(f"No existe un movimiento con id {id_mov}. Usa listar_movimientos para ver los ids.")
    return filas[0]


def _alerta_presupuesto(categoria: str, mes: str) -> str | None:
    pres = db.consultar("SELECT monto FROM presupuestos WHERE categoria=? AND mes=?", (categoria, mes))
    if not pres:
        return None
    gastado = db.consultar(
        "SELECT COALESCE(SUM(monto),0) s FROM movimientos WHERE tipo='gasto' AND categoria=? AND substr(fecha,1,7)=?",
        (categoria, mes))[0]["s"]
    limite = pres[0]["monto"]
    pct = gastado / limite * 100
    if pct > 100:
        return f"EXCEDIDO: llevas ${gastado:.2f} de ${limite:.2f} en {categoria} ({pct:.0f} %)."
    if pct >= 80:
        return f"CERCA DEL LÍMITE: llevas ${gastado:.2f} de ${limite:.2f} en {categoria} ({pct:.0f} %)."
    return None


# ------------------------------------------------------------------ herramientas
def registrar_movimiento(tipo, monto, categoria, descripcion="", fecha=None):
    tipo = _validar_tipo(tipo)
    monto = _validar_monto(monto)
    categoria = _validar_categoria(categoria, tipo)
    fecha = _validar_fecha(fecha)
    descripcion = str(descripcion or "").strip()[:120]
    nuevo_id = db.ejecutar(
        "INSERT INTO movimientos (fecha, tipo, monto, categoria, descripcion) VALUES (?,?,?,?,?)",
        (fecha, tipo, monto, categoria, descripcion))
    resultado = {"ok": True, "id": nuevo_id,
                 "mensaje": f"{tipo.capitalize()} de ${monto:.2f} registrado en {categoria} ({fecha}).",
                 "movimiento": {"id": nuevo_id, "fecha": fecha, "tipo": tipo, "monto": monto,
                                "categoria": categoria, "descripcion": descripcion}}
    if tipo == "gasto":
        alerta = _alerta_presupuesto(categoria, fecha[:7])
        if alerta:
            resultado["alerta_presupuesto"] = alerta
    return resultado


def consultar_saldo(mes=None):
    mes = _validar_mes(mes)
    tot = db.consultar("""SELECT
        COALESCE(SUM(CASE WHEN tipo='ingreso' THEN monto END),0) ing,
        COALESCE(SUM(CASE WHEN tipo='gasto'   THEN monto END),0) gas FROM movimientos""")[0]
    del_mes = db.consultar("""SELECT
        COALESCE(SUM(CASE WHEN tipo='ingreso' THEN monto END),0) ing,
        COALESCE(SUM(CASE WHEN tipo='gasto'   THEN monto END),0) gas
        FROM movimientos WHERE substr(fecha,1,7)=?""", (mes,))[0]
    return {"ok": True,
            "saldo_total": round(tot["ing"] - tot["gas"], 2),
            "mes": mes,
            "ingresos_mes": round(del_mes["ing"], 2),
            "gastos_mes": round(del_mes["gas"], 2),
            "balance_mes": round(del_mes["ing"] - del_mes["gas"], 2)}


def resumen_por_categoria(mes=None, tipo="gasto"):
    mes = _validar_mes(mes)
    tipo = _validar_tipo(tipo)
    filas = db.consultar("""SELECT categoria, ROUND(SUM(monto),2) total, COUNT(*) cantidad
        FROM movimientos WHERE tipo=? AND substr(fecha,1,7)=?
        GROUP BY categoria ORDER BY total DESC""", (tipo, mes))
    total = sum(f["total"] for f in filas)
    for f in filas:
        f["porcentaje"] = round(f["total"] / total * 100, 1) if total else 0
    return {"ok": True, "mes": mes, "tipo": tipo, "total": round(total, 2), "categorias": filas,
            "mensaje": None if filas else f"No hay {tipo}s registrados en {mes}."}


def definir_presupuesto(categoria, monto, mes=None):
    categoria = _validar_categoria(categoria, "gasto")
    monto = _validar_monto(monto)
    mes = _validar_mes(mes)
    db.ejecutar("""INSERT INTO presupuestos (categoria, mes, monto) VALUES (?,?,?)
        ON CONFLICT(categoria, mes) DO UPDATE SET monto=excluded.monto""", (categoria, mes, monto))
    return {"ok": True, "mensaje": f"Presupuesto de ${monto:.2f} para {categoria} en {mes} guardado.",
            "categoria": categoria, "mes": mes, "monto": monto}


def estado_presupuesto(mes=None, categoria=None):
    mes = _validar_mes(mes)
    filtro_cat = _validar_categoria(categoria, "gasto") if categoria else None
    filas = db.consultar("""SELECT p.categoria, p.monto presupuesto,
            COALESCE((SELECT SUM(m.monto) FROM movimientos m WHERE m.tipo='gasto'
                      AND m.categoria=p.categoria AND substr(m.fecha,1,7)=p.mes),0) gastado
        FROM presupuestos p WHERE p.mes=? ORDER BY p.categoria""", (mes,))
    if filtro_cat:
        filas = [f for f in filas if f["categoria"] == filtro_cat]
    alertas = []
    for f in filas:
        f["gastado"] = round(f["gastado"], 2)
        f["restante"] = round(f["presupuesto"] - f["gastado"], 2)
        f["porcentaje_usado"] = round(f["gastado"] / f["presupuesto"] * 100, 1)
        if f["porcentaje_usado"] > 100:
            f["estado"] = "excedido"
            alertas.append(f"{f['categoria']}: excedido por ${-f['restante']:.2f}")
        elif f["porcentaje_usado"] >= 80:
            f["estado"] = "cerca del límite"
            alertas.append(f"{f['categoria']}: va en {f['porcentaje_usado']} %")
        else:
            f["estado"] = "bien"
    sin_pres = db.consultar("""SELECT DISTINCT categoria FROM movimientos WHERE tipo='gasto'
        AND substr(fecha,1,7)=? AND categoria NOT IN (SELECT categoria FROM presupuestos WHERE mes=?)""", (mes, mes))
    return {"ok": True, "mes": mes, "presupuestos": filas, "alertas": alertas,
            "categorias_con_gasto_sin_presupuesto": [s["categoria"] for s in sin_pres],
            "mensaje": None if filas else f"No hay presupuestos definidos para {mes}" +
                                          (f" en {filtro_cat}." if filtro_cat else ".")}


def listar_movimientos(limite=10, categoria=None, mes=None, tipo=None):
    try:
        limite = max(1, min(int(limite or 10), 50))
    except (TypeError, ValueError):
        raise ErrorValidacion("El límite debe ser un número entre 1 y 50.")
    sql, params = "SELECT id, fecha, tipo, monto, categoria, descripcion FROM movimientos WHERE 1=1", []
    if tipo:
        sql += " AND tipo=?"; params.append(_validar_tipo(tipo))
    if categoria:
        cat = _normalizar(categoria)
        if cat not in CATEGORIAS_GASTO + CATEGORIAS_INGRESO:
            raise ErrorValidacion(f"La categoría '{categoria}' no existe.")
        sql += " AND categoria=?"; params.append(cat)
    if mes:
        sql += " AND substr(fecha,1,7)=?"; params.append(_validar_mes(mes))
    sql += " ORDER BY fecha DESC, id DESC LIMIT ?"; params.append(limite)
    filas = db.consultar(sql, tuple(params))
    return {"ok": True, "cantidad": len(filas), "movimientos": filas}


def editar_movimiento(id, monto=None, categoria=None, descripcion=None, fecha=None):
    actual = _validar_id(id)
    if all(v is None for v in (monto, categoria, descripcion, fecha)):
        raise ErrorValidacion("Indica al menos un dato para cambiar (monto, categoría, descripción o fecha).")
    nuevo = dict(actual)
    if monto is not None:
        nuevo["monto"] = _validar_monto(monto)
    if categoria is not None:
        nuevo["categoria"] = _validar_categoria(categoria, actual["tipo"])
    if descripcion is not None:
        nuevo["descripcion"] = str(descripcion).strip()[:120]
    if fecha is not None:
        nuevo["fecha"] = _validar_fecha(fecha)
    db.ejecutar("UPDATE movimientos SET monto=?, categoria=?, descripcion=?, fecha=? WHERE id=?",
                (nuevo["monto"], nuevo["categoria"], nuevo["descripcion"], nuevo["fecha"], actual["id"]))
    cambios = {k: {"antes": actual[k], "ahora": nuevo[k]}
               for k in ("monto", "categoria", "descripcion", "fecha") if actual[k] != nuevo[k]}
    return {"ok": True, "id": actual["id"], "cambios": cambios,
            "mensaje": f"Movimiento {actual['id']} actualizado."}


def eliminar_movimiento(id, confirmado=False):
    actual = _validar_id(id)
    if confirmado is not True and str(confirmado).lower() != "true":
        return {"ok": False, "requiere_confirmacion": True, "movimiento": actual,
                "error": "Acción destructiva: muestra este movimiento al usuario y pregúntale si confirma "
                         "la eliminación. Solo si responde que sí, vuelve a llamar con confirmado=true."}
    db.ejecutar("DELETE FROM movimientos WHERE id=?", (actual["id"],))
    return {"ok": True, "mensaje": f"Movimiento {actual['id']} eliminado "
                                   f"({actual['tipo']} de ${actual['monto']:.2f} en {actual['categoria']})."}


def generar_grafico_gastos(mes=None, tipo_grafico="barras"):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    datos = resumen_por_categoria(mes, "gasto")
    if not datos["categorias"]:
        raise ErrorValidacion(f"No hay gastos en {datos['mes']} para graficar.")
    tipo_grafico = _normalizar(tipo_grafico or "barras")
    if tipo_grafico not in ("barras", "pastel"):
        raise ErrorValidacion("El tipo de gráfico debe ser 'barras' o 'pastel'.")

    cats = [c["categoria"] for c in datos["categorias"]]
    tots = [c["total"] for c in datos["categorias"]]
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=110)
    if tipo_grafico == "pastel":
        ax.pie(tots, labels=cats, autopct="%1.0f%%", startangle=90)
        ax.axis("equal")
    else:
        barras = ax.barh(cats[::-1], tots[::-1], color="#2a6f97")
        ax.bar_label(barras, labels=[f"${t:,.2f}" for t in tots[::-1]], padding=3, fontsize=9)
        ax.set_xlabel("Total gastado ($)")
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_xlim(0, max(tots) * 1.25)
    ax.set_title(f"Gastos por categoría · {datos['mes']}  (total ${datos['total']:,.2f})")
    fig.tight_layout()
    ruta = config.GRAFICOS_DIR / f"gastos_{datos['mes']}_{datetime.now():%H%M%S}.png"
    fig.savefig(ruta)
    plt.close(fig)
    return {"ok": True, "ruta_grafico": str(ruta), "mes": datos["mes"], "total": datos["total"],
            "categorias": datos["categorias"], "mensaje": f"Gráfico guardado en {ruta.name}."}


PALABRAS_CLAVE = {
    "alimentacion": ["supermaxi", "megamaxi", "tia", "aki", "restaurante", "comida", "almuerzo",
                     "kfc", "mcdonald", "panaderia", "mercado", "pizza", "cafe"],
    "transporte": ["gasolina", "combustible", "primax", "petroecuador", "uber", "taxi", "bus", "peaje", "indriver"],
    "servicios": ["luz", "eeasa", "agua", "emapa", "internet", "netlife", "cnt", "claro", "movistar", "celular"],
    "vivienda": ["arriendo", "alquiler", "condominio"],
    "salud": ["farmacia", "fybeca", "sana sana", "medico", "clinica", "laboratorio"],
    "educacion": ["puce", "matricula", "libreria", "curso", "pension"],
    "entretenimiento": ["netflix", "spotify", "cine", "supercines", "disney", "steam"],
    "ropa": ["ropa", "zapatos", "etafashion", "de prati", "tennis"],
}


def _categoria_automatica(descripcion: str, tipo: str) -> str:
    texto = _normalizar(descripcion).replace("_", " ")
    if tipo == "ingreso":
        return "sueldo" if any(p in texto for p in ("sueldo", "nomina", "rol de pagos", "salario")) else "otros_ingresos"
    for categoria, palabras in PALABRAS_CLAVE.items():
        if any(p in texto for p in palabras):
            return categoria
    return "otros"


def importar_csv_banco(ruta_archivo):
    ruta = Path(str(ruta_archivo or "").strip())
    if not ruta.is_absolute():
        ruta = config.BASE_DIR / ruta
    if ruta.suffix.lower() != ".csv":
        raise ErrorValidacion("El archivo debe tener extensión .csv.")
    if not ruta.exists():
        raise ErrorValidacion(f"No encontré el archivo '{ruta_archivo}'. Colócalo en la carpeta datos/.")

    texto = ruta.read_text(encoding="utf-8-sig")
    separador = ";" if texto.count(";") > texto.count(",") else ","
    lector = csv.DictReader(texto.splitlines(), delimiter=separador)
    columnas = {_normalizar(c) for c in (lector.fieldnames or [])}
    if not {"fecha", "descripcion", "monto"} <= columnas:
        raise ErrorValidacion("El CSV debe tener las columnas: fecha, descripcion, monto "
                              "(monto negativo = gasto, positivo = ingreso).")

    importados, duplicados, errores = 0, 0, []
    for n, fila in enumerate(lector, start=2):
        fila = {_normalizar(k): (v or "").strip() for k, v in fila.items() if k}
        try:
            valor = float(fila["monto"].replace("$", "").replace(" ", ""))
            tipo = "gasto" if valor < 0 else "ingreso"
            monto = _validar_monto(abs(valor))
            fecha = _validar_fecha(fila["fecha"])
            desc = fila["descripcion"][:120]
            cat = _categoria_automatica(desc, tipo)
        except (ErrorValidacion, ValueError) as e:
            errores.append(f"Fila {n}: {e}")
            continue
        existe = db.consultar("SELECT 1 FROM movimientos WHERE fecha=? AND tipo=? AND monto=? AND descripcion=?",
                              (fecha, tipo, monto, desc))
        if existe:
            duplicados += 1
            continue
        db.ejecutar("INSERT INTO movimientos (fecha, tipo, monto, categoria, descripcion, origen) "
                    "VALUES (?,?,?,?,?, 'csv')", (fecha, tipo, monto, cat, desc))
        importados += 1
    return {"ok": True, "archivo": ruta.name, "importados": importados,
            "duplicados_omitidos": duplicados, "filas_con_error": errores[:5],
            "mensaje": f"Se importaron {importados} movimientos ({duplicados} duplicados omitidos, "
                       f"{len(errores)} filas con error)."}


# ------------------------------------------------- registro para el tool calling
HERRAMIENTAS = {f.__name__: f for f in (
    registrar_movimiento, consultar_saldo, resumen_por_categoria, definir_presupuesto,
    estado_presupuesto, listar_movimientos, editar_movimiento, eliminar_movimiento,
    generar_grafico_gastos, importar_csv_banco)}

# Las que modifican datos (el evaluador las usa para detectar alucinaciones)
HERRAMIENTAS_ESCRITURA = {"registrar_movimiento", "definir_presupuesto", "editar_movimiento",
                          "eliminar_movimiento", "importar_csv_banco"}

_MES = {"type": "string", "description": "Mes en formato AAAA-MM. Si se omite, se usa el mes actual."}


def _tool(nombre, descripcion, propiedades, requeridos=()):
    return {"type": "function", "function": {
        "name": nombre, "description": descripcion,
        "parameters": {"type": "object", "properties": propiedades, "required": list(requeridos)}}}


TOOLS_SCHEMA = [
    _tool("registrar_movimiento",
          "Guarda UN ingreso o UN gasto ya realizado. Si el usuario menciona varios gastos, llama una vez por cada uno. "
          "No la uses si falta el monto o no se puede deducir la categoría: pregunta primero.",
          {"tipo": {"type": "string", "enum": ["ingreso", "gasto"]},
           "monto": {"type": "number", "description": "Monto positivo en dólares, ej. 12.5"},
           "categoria": {"type": "string", "enum": CATEGORIAS_GASTO + CATEGORIAS_INGRESO,
                         "description": "Gasto: " + ", ".join(CATEGORIAS_GASTO) +
                                        ". Ingreso: " + ", ".join(CATEGORIAS_INGRESO) +
                                        ". Ej.: almuerzo→alimentacion, gasolina→transporte, cine→entretenimiento."},
           "descripcion": {"type": "string", "description": "Detalle corto con las palabras del usuario, ej. 'almuerzo'"},
           "fecha": {"type": "string", "description": "AAAA-MM-DD. Omitir si fue hoy."}},
          ["tipo", "monto", "categoria"]),
    _tool("consultar_saldo",
          "Devuelve el saldo total acumulado y los ingresos, gastos y balance de un mes.",
          {"mes": _MES}),
    _tool("resumen_por_categoria",
          "Suma los gastos (o ingresos) de un mes agrupados por categoría, con porcentajes.",
          {"mes": _MES, "tipo": {"type": "string", "enum": ["gasto", "ingreso"], "description": "Por defecto 'gasto'"}}),
    _tool("definir_presupuesto",
          "Crea o actualiza el presupuesto mensual (límite de gasto) de una categoría.",
          {"categoria": {"type": "string", "enum": CATEGORIAS_GASTO},
           "monto": {"type": "number", "description": "Límite mensual positivo en dólares"}, "mes": _MES},
          ["categoria", "monto"]),
    _tool("estado_presupuesto",
          "Compara lo gastado contra el presupuesto de cada categoría del mes y devuelve alertas de exceso. "
          "Úsala para responder '¿voy bien con mi presupuesto?' o '¿cuánto me queda en X?'.",
          {"mes": _MES, "categoria": {"type": "string", "enum": CATEGORIAS_GASTO,
                                      "description": "Opcional: solo esta categoría"}}),
    _tool("listar_movimientos",
          "Lista los últimos movimientos (con su id), del más reciente al más antiguo. Úsala para encontrar "
          "el id de un movimiento antes de editarlo o eliminarlo.",
          {"limite": {"type": "integer", "description": "Cuántos mostrar (1-50, por defecto 10)"},
           "categoria": {"type": "string"}, "mes": _MES, "tipo": {"type": "string", "enum": ["ingreso", "gasto"]}}),
    _tool("editar_movimiento",
          "Corrige un movimiento existente por su id (monto, categoría, descripción o fecha).",
          {"id": {"type": "integer"}, "monto": {"type": "number"}, "categoria": {"type": "string"},
           "descripcion": {"type": "string"}, "fecha": {"type": "string", "description": "AAAA-MM-DD"}},
          ["id"]),
    _tool("eliminar_movimiento",
          "Elimina un movimiento por su id. Acción destructiva: primero llama con confirmado=false (o sin él), "
          "muestra el movimiento al usuario y solo cuando diga que sí llama con confirmado=true.",
          {"id": {"type": "integer"}, "confirmado": {"type": "boolean", "description": "true solo si el usuario ya confirmó"}},
          ["id"]),
    _tool("generar_grafico_gastos",
          "Genera una imagen PNG con los gastos del mes por categoría.",
          {"mes": _MES, "tipo_grafico": {"type": "string", "enum": ["barras", "pastel"]}}),
    _tool("importar_csv_banco",
          "Importa movimientos desde un CSV del banco con columnas fecha, descripcion, monto "
          "(negativo = gasto). Categoriza automáticamente y omite duplicados.",
          {"ruta_archivo": {"type": "string", "description": "Ruta del CSV, ej. datos/banco_ejemplo.csv"}},
          ["ruta_archivo"]),
]


def ejecutar_herramienta(nombre: str, argumentos: dict) -> dict:
    """Ejecuta la herramienta pedida por el modelo y nunca lanza excepciones hacia el ciclo."""
    funcion = HERRAMIENTAS.get(nombre)
    if funcion is None:
        return {"ok": False, "error": f"La herramienta '{nombre}' no existe."}
    try:
        return funcion(**argumentos)
    except ErrorValidacion as e:
        return {"ok": False, "error": str(e)}
    except TypeError as e:
        return {"ok": False, "error": f"Parámetros incorrectos para {nombre}: {e}"}
    except Exception as e:  # error inesperado: se informa sin tumbar la app
        return {"ok": False, "error": f"Error interno en {nombre}: {type(e).__name__}: {e}"}


if __name__ == "__main__":
    print(json.dumps(TOOLS_SCHEMA, ensure_ascii=False, indent=1)[:1500])
