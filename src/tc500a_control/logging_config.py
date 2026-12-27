import logging
import sys

FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


def configure_logging(level: str = "INFO") -> None:
    """Send application logs to stderr. Called once from each entry point."""
    logging.basicConfig(level=level, format=FORMAT, stream=sys.stderr)
    # Keep noisy BACnet library messages out of the default view.
    logging.getLogger("bacpypes3").setLevel(logging.WARNING)
