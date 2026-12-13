
import logging

from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logger(logging_settings):

    logger = logging.getLogger("novastore")

    logger.setLevel(
        getattr(logging, logging_settings["level"])
    )

    logger.propagate = False

    if logger.handlers:
        return logger

    log_file = Path(logging_settings["file_path"])

    log_file.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    file_handler = RotatingFileHandler(
        filename=log_file,
        maxBytes=logging_settings["max_bytes"],
        backupCount=logging_settings["backup_count"],
        encoding="utf-8"
    )

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    file_handler.setFormatter(formatter)

    logger.addHandler(file_handler)

    return logger
