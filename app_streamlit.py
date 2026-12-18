"""
Interfaz web con Streamlit: historial de conversación, traza de cada paso y gráficos.
Uso:  streamlit run app_streamlit.py
"""
import json

import pandas as pd
import streamlit as st

import db
import tools
from agent import AgenteFinanzas

st.set_page_config(page_title="Agente de finanzas", page_icon="💰", layout="wide")


def crear_agente(version):
    try:
        st.session_state.agente = AgenteFinanzas(version_prompt=version, mostrar_traza=True)
    except RuntimeError as e:  # falta la clave en .env
        st.error(str(e))
        st.stop()
    st.session_state.historial = []
    st.session_state.version = version


# ------------------------------------------------------------------ barra lateral
with st.sidebar:
    st.header("⚙️ Configuración")
    version = st.radio("Prompt de sistema", ["mejorado", "base"], horizontal=True)
    if "agente" not in st.session_state or st.session_state.version != version:
        crear_agente(version)
    agente = st.session_state.agente
    st.caption(f"Modelo: **{agente.modelo}** ({agente.proveedor}) · temperatura {agente.temperatura} · "
               f"máx. {agente.max_iteraciones} pasos")
    if st.button("🧹 Nueva conversación", width="stretch"):
        crear_agente(version)
        st.rerun()

    st.divider()
    st.subheader("📒 Datos guardados")
    saldo = tools.consultar_saldo()
    c1, c2 = st.columns(2)
    c1.metric("Saldo total", f"${saldo['saldo_total']:,.2f}")
    c2.metric(f"Gastos {saldo['mes']}", f"${saldo['gastos_mes']:,.2f}")
    movs = tools.listar_movimientos(limite=8)["movimientos"]
    if movs:
        st.dataframe(pd.DataFrame(movs)[["id", "fecha", "tipo", "monto", "categoria"]],
                     hide_index=True, width="stretch")
    pres = tools.estado_presupuesto()["presupuestos"]
    for p in pres:
        st.progress(min(p["porcentaje_usado"] / 100, 1.0),
                    text=f"{p['categoria']}: ${p['gastado']:.2f} / ${p['presupuesto']:.2f}")
    st.caption(f"BD: {db.ruta_actual()}")

# ------------------------------------------------------------------ chat
st.title("💰 Agente de finanzas personales")
st.caption("Registra gastos e ingresos, controla tu presupuesto y pide resúmenes o gráficos.")


def mostrar_traza(datos):
    with st.expander(f"🔎 Traza · {datos['pasos']} pasos · {datos['latencia']} s · "
                     f"{datos['tokens']['total']} tokens · {len(datos['llamadas'])} herramientas"):
        if not datos["llamadas"]:
            st.write("El modelo respondió sin usar herramientas.")
        for ll in datos["llamadas"]:
            icono = "✅" if ll["resultado"].get("ok") else "⚠️"
            st.markdown(f"**Paso {ll['paso']}** → `{ll['herramienta']}` {icono}")
            st.code("argumentos: " + json.dumps(ll["argumentos"], ensure_ascii=False) +
                    "\nresultado:  " + json.dumps(ll["resultado"], ensure_ascii=False, default=str)[:1200],
                    language="json")


for turno in st.session_state.historial:
    with st.chat_message(turno["rol"]):
        st.markdown(turno["texto"])
        if turno.get("datos"):
            for g in turno["datos"]["graficos"]:
                st.image(g)
            mostrar_traza(turno["datos"])

if texto := st.chat_input("Ej.: Gasté $15 en gasolina y $8 en comida; ¿voy bien con mi presupuesto?"):
    st.session_state.historial.append({"rol": "user", "texto": texto})
    with st.chat_message("user"):
        st.markdown(texto)
    with st.chat_message("assistant"):
        with st.spinner("Pensando…"):
            datos = agente.chat(texto)
        st.markdown(datos["respuesta"])
        for g in datos["graficos"]:
            st.image(g)
        mostrar_traza(datos)
    st.session_state.historial.append({"rol": "assistant", "texto": datos["respuesta"], "datos": datos})
    st.rerun()  # refresca la barra lateral con los datos nuevos
