"""
Configuración del agente.
Las claves de API se leen SOLO desde variables de entorno o el archivo .env
(nunca se escriben en el código ni se muestran en pantalla).
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# Proveedores compatibles con la API de OpenAI (todos usan el mismo cliente)
PROVEEDORES = {
    "groq":   {"base_url": "https://api.groq.com/openai/v1", "env_key": "GROQ_API_KEY"},
    "openai": {"base_url": None, "env_key": "OPENAI_API_KEY"},
    "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai/", "env_key": "GEMINI_API_KEY"},
    "ollama": {"base_url": "http://localhost:11434/v1", "env_key": None},
}

PROVEEDOR = os.getenv("LLM_PROVIDER", "groq").lower()
MODELO = os.getenv("LLM_MODEL", "openai/gpt-oss-20b")
TEMPERATURA = float(os.getenv("LLM_TEMPERATURE", "0.2"))
MAX_ITERACIONES = int(os.getenv("MAX_ITERACIONES", "6"))

DB_PATH = os.getenv("FINANZAS_DB", str(BASE_DIR / "datos" / "finanzas.db"))
LOG_DIR = BASE_DIR / "logs"
GRAFICOS_DIR = BASE_DIR / "graficos"
DATOS_DIR = BASE_DIR / "datos"
RESULTADOS_DIR = BASE_DIR / "resultados"

for carpeta in (LOG_DIR, GRAFICOS_DIR, DATOS_DIR, RESULTADOS_DIR):
    carpeta.mkdir(exist_ok=True)


def crear_cliente(proveedor: str | None = None):
    """Crea el cliente OpenAI apuntando al proveedor elegido."""
    from openai import OpenAI

    proveedor = (proveedor or PROVEEDOR).lower()
    if proveedor not in PROVEEDORES:
        raise ValueError(f"Proveedor '{proveedor}' no soportado. Usa: {', '.join(PROVEEDORES)}")

    datos = PROVEEDORES[proveedor]
    if datos["env_key"]:
        clave = os.getenv(datos["env_key"])
        if not clave:
            raise RuntimeError(
                f"Falta la variable {datos['env_key']} en el archivo .env "
                f"(copia .env.example como .env y pega tu clave ahí)."
            )
    else:
        clave = "ollama"  # Ollama no necesita clave real

    return OpenAI(api_key=clave, base_url=datos["base_url"], max_retries=6, timeout=90)
