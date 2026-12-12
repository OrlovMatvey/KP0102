import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app import seed_demo
from ticketdesk.server import MAX_BODY_BYTES, make_server
from ticketdesk.service import TicketService
from ticketdesk.storage import TicketRepository


class TestTicketDeskIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test.sqlite3"
        self.repo = TicketRepository(self.db_path)
        self.service = TicketService(self.repo)
        self.static_dir = Path(__file__).resolve().parent.parent / "static"
        self.server = make_server(self.service, self.static_dir, "127.0.0.1", 0, "Test")
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp_dir.cleanup()

    def _request(self, method, path, data=None, raw_body=None):
        url = self.base_url + path
        headers = {"Content-Type": "application/json"}
        body = raw_body if raw_body is not None else (
            json.dumps(data).encode("utf-8") if data is not None else None
        )
        req = Request(url, data=body, headers=headers, method=method)
        try:
            with urlopen(req) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_14_fr05_fr09_http_create_and_status_lifecycle(self):
        code, created = self._request("POST", "/api/tickets", {"title": "Настройка сети"})
        self.assertEqual(code, 201)
        ticket = created["ticket"]
        self.assertEqual(ticket["status"], "new")
        self.assertEqual(ticket["priority"], "medium")

        code, updated = self._request(
            "PATCH", f"/api/tickets/{ticket['id']}/status", {"status": "in_progress"}
        )
        self.assertEqual(code, 200)
        self.assertEqual(updated["ticket"]["status"], "in_progress")
        self.assertGreaterEqual(updated["ticket"]["updated_at"], ticket["created_at"])

    def test_15_fr10_fr11_history_records_real_previous_status_and_order(self):
        t = self.service.create_ticket({"title": "Замена картриджа"})
        code, empty_hist = self._request("GET", f"/api/tickets/{t['id']}/history")
        self.assertEqual(code, 200)
        self.assertEqual(empty_hist["history"], [])

        self.service.change_ticket_status(t["id"], "in_progress")
        self.service.change_ticket_status(t["id"], "done")

        code, hist_body = self._request("GET", f"/api/tickets/{t['id']}/history")
        hist = hist_body["history"]
        self.assertEqual(len(hist), 2)
        self.assertEqual(hist[0]["previous_status"], "in_progress")
        self.assertEqual(hist[0]["new_status"], "done")
        self.assertEqual(hist[1]["previous_status"], "new")
        self.assertEqual(hist[1]["new_status"], "in_progress")

    def test_16_fr13_filter_by_priority(self):
        self.service.create_ticket({"title": "Задача 1", "priority": "low"})
        self.service.create_ticket({"title": "Задача 2", "priority": "high"})
        code, body = self._request("GET", "/api/tickets?priority=high")
        self.assertEqual(code, 200)
        self.assertEqual(len(body["tickets"]), 1)
        self.assertEqual(body["tickets"][0]["title"], "Задача 2")

    def test_17_fr14_search_substring_cyrillic_in_title_and_desc(self):
        self.service.create_ticket({
            "title": "Проблема с монитором",
            "description": "Кабинет 304, мигает экран",
        })
        self.assertEqual(len(self.service.list_tickets(query="МОНИТОР")), 1)
        self.assertEqual(len(self.service.list_tickets(query="кабинет 304")), 1)
        self.assertEqual(len(self.service.list_tickets(query="принтер")), 0)

    def test_18_fr15_fr16_combined_filters_and_desc_order(self):
        t1 = self.service.create_ticket({"title": "Принтер 1", "priority": "high"})
        t2 = self.service.create_ticket({"title": "Принтер 2", "priority": "high"})
        self.service.create_ticket({"title": "Принтер 3", "priority": "low"})

        res = self.service.list_tickets(status="new", priority="high", query="принтер")
        self.assertEqual([item["id"] for item in res], [t2["id"], t1["id"]])

    def test_19_fr17_fr18_report_counts_all_statuses_including_done(self):
        self.service.create_ticket({"title": "Заявка 1", "priority": "low"})
        t2 = self.service.create_ticket({"title": "Заявка 2", "priority": "high"})
        self.service.change_ticket_status(t2["id"], "in_progress")
        self.service.change_ticket_status(t2["id"], "done")

        code, rep = self._request("GET", "/api/report")
        self.assertEqual(code, 200)
        self.assertEqual(rep["total"], 2)
        self.assertEqual(rep["by_status"], {"new": 1, "in_progress": 0, "done": 1, "cancelled": 0})
        self.assertEqual(rep["by_priority"], {"low": 1, "medium": 0, "high": 1})

    def test_20_fr19_delete_ticket_cascades_history(self):
        t = self.service.create_ticket({"title": "Удаляемая заявка"})
        self.service.change_ticket_status(t["id"], "cancelled")
        code, body = self._request("DELETE", f"/api/tickets/{t['id']}")
        self.assertEqual(code, 200)
        self.assertEqual(body["deleted"], t["id"])
        self.assertEqual(self.repo.history(t["id"]), [])

    def test_21_fr20_sqlite_persistence_across_restarts(self):
        t = self.service.create_ticket({"title": "Постоянная запись"})
        restarted_service = TicketService(TicketRepository(self.db_path))
        loaded = restarted_service.get_ticket(t["id"])
        self.assertEqual(loaded["title"], "Постоянная запись")

    def test_22_fr21_http_404_for_missing_ticket_and_route(self):
        for method, path in [
            ("GET", "/api/tickets/999"),
            ("PATCH", "/api/tickets/999"),
            ("PATCH", "/api/tickets/999/status"),
            ("GET", "/api/tickets/999/history"),
            ("DELETE", "/api/tickets/999"),
            ("GET", "/api/unknown"),
        ]:
            payload = {"title": "Test"} if method == "PATCH" and not path.endswith("status") else (
                {"status": "cancelled"} if method == "PATCH" else None
            )
            code, body = self._request(method, path, data=payload)
            self.assertEqual(code, 404)
            self.assertIn("error", body)

    def test_23_fr22_http_400_on_bad_json_and_oversized_body(self):
        code, body = self._request("POST", "/api/tickets", raw_body=b"{broken json")
        self.assertEqual(code, 400)
        self.assertIn("error", body)

        oversized = b'{"title": "' + (b"a" * MAX_BODY_BYTES) + b'"}'
        code, body = self._request("POST", "/api/tickets", raw_body=oversized)
        self.assertEqual(code, 400)
        self.assertIn("error", body)

    def test_24_api_health_and_meta_endpoints(self):
        code, health = self._request("GET", "/api/health")
        self.assertEqual(code, 200)
        self.assertEqual(health, {"ok": True})

        code, meta = self._request("GET", "/api/meta")
        self.assertEqual(code, 200)
        self.assertEqual(meta["name"], "TicketDesk")

    def test_25_fr24_seed_demo_only_when_empty(self):
        seed_demo(self.service)
        self.assertEqual(self.service.report()["total"], 5)
        seed_demo(self.service)
        self.assertEqual(self.service.report()["total"], 5)


if __name__ == "__main__":
    unittest.main()
