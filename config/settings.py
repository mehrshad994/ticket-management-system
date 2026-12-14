import os
import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


# Load environment variables from the project .env file.
# Values already present in the real environment take precedence.

try:
    from dotenv import load_dotenv

    load_dotenv(
        PROJECT_ROOT / ".env",
        override=False
    )

except ImportError:
    pass

SETTINGS_FILE = (
    Path(__file__).resolve().parent / "settings.json"
)


def load_settings():
    if not SETTINGS_FILE.exists():
        raise FileNotFoundError(
            f"Settings file not found: {SETTINGS_FILE}"
        )

    with SETTINGS_FILE.open("r", encoding="utf-8") as file:
        settings = json.load(file)

    if not isinstance(settings, dict):
        raise ValueError(
            "Settings must contain a JSON object."
        )

    storage_settings = settings.get("storage")
    logging_settings = settings.get("logging")

    if not isinstance(storage_settings, dict):
        raise ValueError(
            "Storage settings are missing or invalid."
        )

    if not isinstance(logging_settings, dict):
        raise ValueError(
            "Logging settings are missing or invalid."
        )

    required_storage_keys = ["file_path"]

    required_logging_keys = [
        "file_path",
        "level",
        "max_bytes",
        "backup_count"
    ]

    for key in required_storage_keys:
        if key not in storage_settings:
            raise ValueError(
                f"Missing storage setting: {key}"
            )

    for key in required_logging_keys:
        if key not in logging_settings:
            raise ValueError(
                f"Missing logging setting: {key}"
            )

    level = logging_settings["level"]

    if not isinstance(level, str):
        raise ValueError(
            "Logging level must be a string."
        )

    level = level.upper()

    allowed_levels = [
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL"
    ]

    if level not in allowed_levels:
        raise ValueError(
            f"Invalid logging level: {level}"
        )

    max_bytes = logging_settings["max_bytes"]
    backup_count = logging_settings["backup_count"]

    if (
        not isinstance(max_bytes, int)
        or isinstance(max_bytes, bool)
        or max_bytes <= 0
    ):
        raise ValueError(
            "max_bytes must be a positive integer."
        )

    if (
        not isinstance(backup_count, int)
        or isinstance(backup_count, bool)
        or backup_count < 0
    ):
        raise ValueError(
            "backup_count must be a non-negative integer."
        )

    storage_path = Path(storage_settings["file_path"])
    log_path = Path(logging_settings["file_path"])

    if not storage_path.is_absolute():
        storage_path = PROJECT_ROOT / storage_path

    if not log_path.is_absolute():
        log_path = PROJECT_ROOT / log_path

    settings["storage"]["file_path"] = str(storage_path)
    settings["logging"]["file_path"] = str(log_path)
    settings["logging"]["level"] = level
    jwt_secret_key = os.getenv("JWT_SECRET_KEY")

    if not jwt_secret_key:
        raise ValueError(
            "JWT_SECRET_KEY environment variable is required."
        )

    if len(jwt_secret_key.encode("utf-8")) < 32:
        raise ValueError(
            "JWT_SECRET_KEY must contain at least 32 bytes."
        )

    jwt_algorithm = "HS256"

    jwt_expire_minutes_raw = os.getenv(
        "JWT_ACCESS_TOKEN_EXPIRE_MINUTES",
        "30"
    )

    try:
        jwt_expire_minutes = int(jwt_expire_minutes_raw)

    except ValueError as error:
        raise ValueError(
            "JWT_ACCESS_TOKEN_EXPIRE_MINUTES must be an integer."
        ) from error

    if jwt_expire_minutes <= 0:
        raise ValueError(
            "JWT_ACCESS_TOKEN_EXPIRE_MINUTES must be positive."
        )

    jwt_issuer = os.getenv(
        "JWT_ISSUER",
        "novastore"
    )

    if not jwt_issuer.strip():
        raise ValueError(
            "JWT_ISSUER cannot be empty."
        )

    settings["auth"] = {
        "secret_key": jwt_secret_key,
        "algorithm": jwt_algorithm,
        "access_token_expire_minutes": jwt_expire_minutes,
        "issuer": jwt_issuer
    }

    return settings
