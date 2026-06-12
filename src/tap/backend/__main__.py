import uvicorn

from tap.backend.app import create_app
from tap.logging import setup_logging
from tap.settings import Settings


def main() -> None:
    settings = Settings()
    setup_logging(settings.log_level)
    uvicorn.run(
        create_app(settings),
        host=settings.backend_host,
        port=settings.backend_port,
        log_config=None,
    )


if __name__ == "__main__":
    main()
