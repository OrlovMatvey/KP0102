import unittest
from unittest.mock import MagicMock

from ticketdesk.service import TicketNotFound, TicketService, ValidationError


class TestTicketServiceUnit(unittest.TestCase):
    def setUp(self):
        self.repo = MagicMock()
        self.service = TicketService(self.repo)

    def test_01_fr01_title_spaces_only_rejected(self):
        with self.assertRaises(ValidationError):
            self.service.create_ticket({"title": "   "})

    def test_02_fr01_title_length_boundaries_after_trim(self):
        with self.assertRaises(ValidationError):
            self.service.create_ticket({"title": "  ab  "})
        with self.assertRaises(ValidationError):
            self.service.create_ticket({"title": "a" * 101})

        self.repo.create.return_value = {"id": 1, "title": "abc"}
        res = self.service.create_ticket({"title": "  abc  "})
        self.assertEqual(res["title"], "abc")
        self.repo.create.assert_called_with("abc", "", "medium")

    def test_03_fr02_title_invalid_types(self):
        for bad_title in (None, 123, ["title"], {}):
            with self.assertRaises(ValidationError):
                self.service.create_ticket({"title": bad_title})

    def test_04_fr03_description_optional_and_max_length(self):
        with self.assertRaises(ValidationError):
            self.service.create_ticket({"title": "Valid", "description": "x" * 501})
        with self.assertRaises(ValidationError):
            self.service.create_ticket({"title": "Valid", "description": 123})

        self.service.create_ticket({"title": "Valid", "description": "  Текст  "})
        self.repo.create.assert_called_with("Valid", "Текст", "medium")

    def test_05_fr04_priority_default_and_validation(self):
        with self.assertRaises(ValidationError):
            self.service.create_ticket({"title": "Valid", "priority": "urgent"})
        self.service.create_ticket({"title": "Valid", "priority": "high"})
        self.repo.create.assert_called_with("Valid", "", "high")

    def test_06_fr05_create_non_dict_payload(self):
        with self.assertRaises(ValidationError):
            self.service.create_ticket(["not", "a", "dict"])

    def test_07_fr06_update_ticket_changes_priority(self):
        self.repo.get.return_value = {
            "id": 1,
            "title": "Old",
            "description": "Desc",
            "priority": "low",
            "status": "new",
        }
        self.service.update_ticket(1, {"priority": "high"})
        self.repo.update.assert_called_once_with(1, {"priority": "high"})

    def test_08_fr06_update_ticket_partial_title_and_desc(self):
        self.repo.get.return_value = {"id": 1, "status": "new"}
        self.service.update_ticket(1, {"title": "  Новое имя  "})
        self.repo.update.assert_called_once_with(1, {"title": "Новое имя"})

    def test_09_fr07_reject_empty_or_unknown_fields(self):
        self.repo.get.return_value = {"id": 1, "status": "new"}
        with self.assertRaises(ValidationError):
            self.service.update_ticket(1, {})
        with self.assertRaises(ValidationError):
            self.service.update_ticket(1, {"status": "done"})
        with self.assertRaises(ValidationError):
            self.service.create_ticket({"title": "Valid", "extra": 1})

    def test_10_fr08_allowed_state_transitions(self):
        allowed = [
            ("new", "in_progress"),
            ("new", "cancelled"),
            ("in_progress", "done"),
            ("in_progress", "cancelled"),
        ]
        for current, target in allowed:
            self.repo.get.return_value = {"id": 1, "status": current}
            self.service.change_ticket_status(1, target)
            self.repo.change_status.assert_called_with(1, target)

    def test_11_fr08_forbidden_state_transitions(self):
        forbidden = [
            ("new", "new"),
            ("new", "done"),
            ("in_progress", "new"),
            ("in_progress", "in_progress"),
            ("done", "new"),
            ("done", "in_progress"),
            ("done", "cancelled"),
            ("cancelled", "new"),
            ("cancelled", "in_progress"),
            ("cancelled", "done"),
        ]
        for current, target in forbidden:
            self.repo.get.return_value = {"id": 1, "status": current}
            with self.assertRaises(ValidationError, msg=f"{current} -> {target}"):
                self.service.change_ticket_status(1, target)

    def test_12_fr12_list_tickets_validates_filters(self):
        with self.assertRaises(ValidationError):
            self.service.list_tickets(status="unknown")
        with self.assertRaises(ValidationError):
            self.service.list_tickets(priority="critical")
        with self.assertRaises(ValidationError):
            self.service.list_tickets(query="q" * 201)

    def test_13_fr21_ticket_not_found_exceptions(self):
        self.repo.get.return_value = None
        with self.assertRaises(TicketNotFound):
            self.service.get_ticket(999)
        with self.assertRaises(TicketNotFound):
            self.service.update_ticket(999, {"title": "New title"})
        with self.assertRaises(TicketNotFound):
            self.service.change_ticket_status(999, "in_progress")
        with self.assertRaises(TicketNotFound):
            self.service.ticket_history(999)
        with self.assertRaises(TicketNotFound):
            self.service.delete_ticket(999)


if __name__ == "__main__":
    unittest.main()
