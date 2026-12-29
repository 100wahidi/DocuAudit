import logging
import sys
from pathlib import Path


class ColorFormatter(logging.Formatter):
    COLORS = {
    logging.DEBUG: "\033[36m", # Cyan
    logging.INFO: "\033[32m", # Green
    logging.WARNING: "\033[33m", # Yellow
    logging.ERROR: "\033[31m", # Red
    logging.CRITICAL: "\033[35m", # Magenta
    }

    RESET = "\033[0m"

    def format(self, record):
        color = self.COLORS.get(record.levelno, self.RESET)

        fmt = (
        f"{color}"
        "[%(asctime)s] "
        "[%(levelname)s] "
        "[%(name)s] "
        "%(message)s"
        f"{self.RESET}"
        )

        formatter = logging.Formatter(
        fmt=fmt,
        datefmt="%Y-%m-%d %H:%M:%S",
        )

        return formatter.format(record)


    class Logger:
        @staticmethod
        def get_logger(
        name: str,
        log_dir: str = "logs",
        level: int = logging.INFO,
        ) -> logging.Logger:

            logger = logging.getLogger(name)

            if logger.handlers:
                return logger

            logger.setLevel(level)

            Path(log_dir).mkdir(exist_ok=True)

            # Console Handler
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setFormatter(ColorFormatter())

            # File Handler
            file_handler = logging.FileHandler(
            f"{log_dir}/{name}.log",
            encoding="utf-8",
            )

            file_handler.setFormatter(
            logging.Formatter(
            "[%(asctime)s] "
            "[%(levelname)s] "
            "[%(name)s] "
            "%(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
            )
            )

            logger.addHandler(console_handler)
            logger.addHandler(file_handler)

            return logger