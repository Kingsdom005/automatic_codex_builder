"""日志工具：统一控制台彩色输出 + 可选文件日志。"""

import logging
import sys

_COLORS = {
    "DEBUG": "\033[36m",
    "INFO": "\033[32m",
    "WARNING": "\033[33m",
    "ERROR": "\033[31m",
    "CRITICAL": "\033[41m",
}
_RESET = "\033[0m"


class _ColorFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        color = _COLORS.get(record.levelname, "")
        msg = super().format(record)
        if color and sys.stdout.isatty():
            return f"{color}{msg}{_RESET}"
        return msg


def get_logger(name: str = "acb") -> logging.Logger:
    return logging.getLogger(name)


def setup_logging(level: int = logging.INFO, log_file: str = None) -> logging.Logger:
    logger = logging.getLogger("acb")
    logger.setLevel(level)
    # 避免重复添加 handler
    if getattr(logger, "_acb_configured", False):
        return logger

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(_ColorFormatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(console)

    if log_file:
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)

    logger._acb_configured = True
    logger.propagate = False
    return logger
