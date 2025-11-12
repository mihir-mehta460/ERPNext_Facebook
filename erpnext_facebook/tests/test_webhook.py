import frappe
import json
from frappe.tests.utils import FrappeTestCase
from unittest.mock import patch

class TestFacebookWebhook(FrappeTestCase):
    def test_webhook_enqueue_and_create_lead(self):
        # create Facebook Settings singleton
        if not frappe.db.exists("DocType", "Facebook Settings"):
            # test skip if doctype absent in test environment
            return

        settings = frappe.get_single("Facebook Settings")
        settings.page_access_token = "DUMMY_TOKEN"
        settings.webhook_verify_token = "TEST_TOKEN"
        settings.save()

        # Mock requests.get to return a fake lead payload
        fake_lead = {
            "id": "12345",
            "field_data": [
                {"name": "full_name", "values": ["Test Lead"]},
                {"name": "email", "values": ["test@example.com"]},
                {"name": "phone_number", "values": ["+911234567890"]}
            ]
        }

        with patch("erpnext_facebook.api.requests.get") as mock_get:
            mock_resp = type("R", (), {"status_code": 200, "json": lambda: fake_lead, "text": json.dumps(fake_lead)})
            mock_get.return_value = mock_resp

            # call background function directly
            from erpnext_facebook.api import fetch_and_create_lead
            fetch_and_create_lead("12345", page_id="99999")

            # assert lead created
            lead = frappe.get_all("Lead", filters={"email_id": "test@example.com"}, limit=1)
            assert lead, "Lead with test@example.com should be created"

