def main() -> None:
    import uvicorn

    from tc500a_control.settings import get_settings

    settings = get_settings()

    uvicorn.Server(
        uvicorn.Config(
            "tc500a_control.app:app",
            host=f"{settings.api_host}",
            port=settings.api_port,
            workers=1,
        )
    ).run()
