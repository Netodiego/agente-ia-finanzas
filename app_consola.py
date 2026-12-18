"""
Interfaz de consola para conversar con el agente.
Uso:  python app_consola.py            (prompt mejorado)
      python app_consola.py base       (prompt base)
Comandos: /reiniciar (borra la memoria de conversación), /salir
"""
import sys

import config
import db
from agent import AgenteFinanzas


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else "mejorado"
    agente = AgenteFinanzas(version_prompt=version)
    print(f"\n💰 Agente de finanzas personales · prompt: {version} · modelo: {agente.modelo} "
          f"({agente.proveedor}) · temperatura: {agente.temperatura}")
    print(f"   Base de datos: {db.ruta_actual()}")
    print(f"   Traza también en: {config.LOG_DIR}")
    print("   Escribe /reiniciar para borrar la memoria de la conversación o /salir para terminar.\n")

    while True:
        try:
            texto = input("Tú: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n¡Hasta luego!")
            break
        if not texto:
            continue
        if texto.lower() in ("/salir", "salir", "exit"):
            print("¡Hasta luego! Tus datos quedan guardados.")
            break
        if texto.lower() == "/reiniciar":
            agente.reiniciar()
            print("🧹 Memoria de conversación borrada (los datos siguen en la base).\n")
            continue
        resultado = agente.chat(texto)
        print(f"\nAgente: {resultado['respuesta']}")
        for g in resultado["graficos"]:
            print(f"   📊 Gráfico: {g}")
        print()


if __name__ == "__main__":
    main()
