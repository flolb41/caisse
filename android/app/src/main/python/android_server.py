import os
import secrets
import sys
import threading
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server


_lock = threading.Lock()
_server = None
_server_thread = None


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def _secret_key(data_dir):
    secret_path = Path(data_dir) / "django-secret.key"
    try:
        return secret_path.read_text(encoding="ascii")
    except FileNotFoundError:
        key = secrets.token_urlsafe(64)
        try:
            with secret_path.open("x", encoding="ascii") as secret_file:
                secret_file.write(key)
        except FileExistsError:
            return secret_path.read_text(encoding="ascii")
        return key


def start(data_dir, project_dir, setup_token):
    global _server, _server_thread

    with _lock:
        if _server_thread is not None and _server_thread.is_alive():
            return _server.server_port

        data_path = Path(data_dir)
        project_path = Path(project_dir)
        database_path = data_path / "bar.sqlite3"
        media_path = data_path / "media"
        private_media_path = data_path / "private_media"
        media_path.mkdir(parents=True, exist_ok=True)
        private_media_path.mkdir(parents=True, exist_ok=True)
        sys.path.insert(0, str(project_path))
        os.environ.update(
            {
                "DJANGO_SETTINGS_MODULE": "bar_associatif.settings",
                "DJANGO_DEBUG": "true",
                "DJANGO_ANDROID_STANDALONE": "true",
                "DJANGO_ANDROID_INITIAL_SETUP_TOKEN": setup_token,
                "DJANGO_SECRET_KEY": _secret_key(data_path),
                "DJANGO_ALLOWED_HOSTS": "127.0.0.1,localhost",
                "DJANGO_DATABASE_PATH": str(database_path),
                "DJANGO_MEDIA_ROOT": str(media_path),
                "DJANGO_PRIVATE_MEDIA_ROOT": str(private_media_path),
            }
        )

        import django

        django.setup()

        from django.contrib.staticfiles.handlers import StaticFilesHandler
        from django.core.handlers.wsgi import WSGIHandler
        from django.core.management import call_command

        call_command("migrate", interactive=False, verbosity=0)
        application = StaticFilesHandler(WSGIHandler())
        _server = make_server(
            "127.0.0.1",
            0,
            application,
            server_class=ThreadingWSGIServer,
        )
        _server_thread = threading.Thread(target=_server.serve_forever, daemon=True)
        _server_thread.start()
        return _server.server_port


def stop():
    global _server, _server_thread

    with _lock:
        if _server is None:
            return
        server = _server
        thread = _server_thread
        server.shutdown()
        server.server_close()
        if thread is not None:
            thread.join(timeout=5)

        from django.db import connections

        connections.close_all()
        _server = None
        _server_thread = None
