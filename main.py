"""Run the FastAPI application using environment-backed host and port settings."""

import uvicorn

import config


def main() -> None:
    config.reload_config()
    uvicorn.run("backend.main:app", host=config.API_HOST, port=config.API_PORT)


if __name__ == "__main__":
    main()
