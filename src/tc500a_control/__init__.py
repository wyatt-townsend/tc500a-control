def main() -> None:
    import uvicorn

    from tc500a_control.logging_config import configure_logging
    from tc500a_control.settings import get_settings

    settings = get_settings()
    configure_logging(settings.log_level)

    uvicorn.Server(
        uvicorn.Config(
            "tc500a_control.app:app",
            host=f"{settings.api_host}",
            port=settings.api_port,
            workers=1,
            log_config=None,
        )
    ).run()
