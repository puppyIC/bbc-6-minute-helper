import os

from waitress import serve

from app import APP_HOST, APP_PORT, app


if __name__ == "__main__":
    host = os.getenv("APP_HOST", APP_HOST)
    port = int(os.getenv("APP_PORT", str(APP_PORT)))
    serve(app, host=host, port=port, threads=8)
