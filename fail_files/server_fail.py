"""HTTP API и статический интерфейс. Только стандартная библиотека Python."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from fail_files.service_fail import TicketNotFound, ValidationError


MAX_BODY_BYTES = 100_000


def create_handler(service, static_dir, version_label="Эталонная"):
    static_dir = Path(static_dir)

    class Handler(BaseHTTPRequestHandler):
        server_version = "TicketDesk/1.0"

        def _json(self, status, obj):
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _static(self, filename, mime):
            path = static_dir / filename
            try:
                content = path.read_bytes()
            except FileNotFoundError:
                return self._json(404, {"error": "Файл не найден"})
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)

        def _payload(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise ValidationError("Некорректная длина тела запроса") from exc
            if length <= 0 or length > MAX_BODY_BYTES:
                raise ValidationError("Пустое или слишком большое тело запроса")
            try:
                return json.loads(self.rfile.read(length).decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise ValidationError("Некорректный JSON") from exc

        @staticmethod
        def _ticket_path(path):
            parts = path.strip("/").split("/")
            if len(parts) < 3 or parts[:2] != ["api", "tickets"]:
                return None
            try:
                number = int(parts[2])
            except ValueError:
                return None
            if number < 1:
                return None
            return number, parts[3:]

        def _route(self, method):
            parsed = urlsplit(self.path)
            path = parsed.path
            if method == "GET" and path in ("/", "/index.html"):
                return self._static("index.html", "text/html; charset=utf-8")
            static_paths = {
                "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
                "/static/style.css": ("style.css", "text/css; charset=utf-8"),
            }
            if method == "GET" and path in static_paths:
                return self._static(*static_paths[path])
            if method == "GET" and path == "/api/meta":
                return self._json(200, {"name": "TicketDesk", "version": version_label})
            if method == "GET" and path == "/api/health":
                return self._json(200, {"ok": True})
            if method == "GET" and path == "/api/report":
                return self._json(200, service.report())
            if path == "/api/tickets":
                if method == "GET":
                    params = parse_qs(parsed.query, keep_blank_values=True)
                    return self._json(200, {"tickets": service.list_tickets(
                        status=params.get("status", [None])[0],
                        priority=params.get("priority", [None])[0],
                        query=params.get("query", [None])[0],
                    )})
                if method == "POST":
                    return self._json(201, {"ticket": service.create_ticket(self._payload())})
            ticket_path = self._ticket_path(path)
            if ticket_path:
                ticket_id, rest = ticket_path
                if rest == []:
                    if method == "GET":
                        return self._json(200, {"ticket": service.get_ticket(ticket_id)})
                    if method == "PATCH":
                        return self._json(200, {"ticket": service.update_ticket(ticket_id, self._payload())})
                    if method == "DELETE":
                        service.delete_ticket(ticket_id)
                        return self._json(200, {"deleted": ticket_id})
                if rest == ["status"] and method == "PATCH":
                    body = self._payload()
                    if not isinstance(body, dict) or set(body) != {"status"}:
                        raise ValidationError("Необходимо передать только поле status")
                    return self._json(200, {"ticket": service.change_ticket_status(ticket_id, body["status"])})
                if rest == ["history"] and method == "GET":
                    return self._json(200, {"history": service.ticket_history(ticket_id)})
            return self._json(404, {"error": "Маршрут не найден"})

        def _run(self, method):
            try:
                self._route(method)
            except ValidationError as exc:
                self._json(400, {"error": str(exc)})
            except TicketNotFound as exc:
                self._json(404, {"error": str(exc)})
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            self._run("GET")

        def do_POST(self):
            self._run("POST")

        def do_PATCH(self):
            self._run("PATCH")

        def do_DELETE(self):
            self._run("DELETE")

        def log_message(self, fmt, *args):
            # Преподаватель видит обращения к API в терминале.
            super().log_message(fmt, *args)

    return Handler


def make_server(service, static_dir, host="127.0.0.1", port=8765, version_label="Эталонная"):
    server = ThreadingHTTPServer((host, port), create_handler(service, static_dir, version_label))
    server.daemon_threads = True
    return server