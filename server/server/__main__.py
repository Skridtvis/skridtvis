import logging

import uvicorn

from .app import make_app
from .receive import protocol
from .settings import Settings


def main():
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    s = Settings.from_env()
    if quiet := s.no_alarm():
        logging.warning(quiet)
    uvicorn.run(make_app(s), host=s.host, port=s.port, access_log=False, log_level="warning", timeout_keep_alive=75,
                timeout_graceful_shutdown=10, http=protocol(s.receive_seconds))


if __name__ == "__main__":
    main()
