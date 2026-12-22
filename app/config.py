"""Configuración leída de variables de entorno (o de un archivo .env en local)."""
import os

from dotenv import load_dotenv


def _env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "si", "sí", "on")


def load_config() -> dict:
    load_dotenv()
    return {
        # Interruptor de las operaciones que ESCRIBEN en LobbyPMS (crear y cancelar reservas).
        # Apagado por defecto: sin esto en "true" ninguna escritura sale del servicio.
        "BOOKINGS_ENABLED": _env_bool("BOOKINGS_ENABLED", False),
        # Token de API de la cuenta de LobbyPMS. Solo vive en el servidor; nunca se registra ni se devuelve.
        "LOBBY_TOKEN": os.environ.get("LOBBY_TOKEN", ""),
        # Clave que GHL envía en la cabecera X-Secret. Sin ella el servicio responde 401.
        "SERVICE_SECRET": os.environ.get("SERVICE_SECRET", ""),
        "LOBBY_BASE": os.environ.get("LOBBY_BASE", "https://api.lobbypms.com/api/v1"),
        # query = parámetro api_token en la URL; bearer = cabecera Authorization
        "LOBBY_AUTH_MODE": os.environ.get("LOBBY_AUTH_MODE", "query"),
        "LOBBY_TIMEOUT": float(os.environ.get("LOBBY_TIMEOUT", "20")),
        "TIMEZONE": os.environ.get("TIMEZONE", "America/Bogota"),
    }
