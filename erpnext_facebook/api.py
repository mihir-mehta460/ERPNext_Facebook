import json
import requests
import frappe
from frappe import _
from frappe.utils import now_datetime
from frappe.integrations.utils import create_request_log
from werkzeug.wrappers import Response

API_VERSION = "v18.0"  # configurable Graph API version

@frappe.whitelist(allow_guest=True)
def webhook():
    """
    Facebook webhook for verification (GET) and event delivery (POST).
    Returns werkzeug Response objects directly to avoid frappe.build_response issues.
    """
    try:
        req = frappe.request
        method = (req.method or "").upper()
    except Exception:
        frappe.log_error(frappe.get_traceback(), "Facebook Webhook: request init failed")
        return Response("Server error", status=500, mimetype="text/plain")

    # --- GET verification ---
    if method == "GET":
        try:
            hub_mode = frappe.form_dict.get("hub.mode")
            hub_token = frappe.form_dict.get("hub.verify_token")
            hub_challenge = frappe.form_dict.get("hub.challenge")
            
            # Log the verification request for debugging
            frappe.log_error(
                f"Facebook Webhook Verification Request:\n"
                f"  Mode: {hub_mode}\n"
                f"  Token: {hub_token}\n"
                f"  Challenge: {hub_challenge}\n"
                f"  All params: {dict(frappe.form_dict)}",
                "Facebook Webhook Verification"
            )
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Facebook Webhook: failed to read query params")
            return Response("Bad Request", status=400, mimetype="text/plain")

        # Get webhook verify token from Facebook Settings
        saved_token = None
        try:
            s = frappe.get_single("Facebook Settings")
            saved_token = getattr(s, "webhook_verify_token", None) or ""
            saved_token = saved_token.strip()
            
            # Log what token we're using
            frappe.log_error(
                f"Facebook Webhook Verification Check:\n"
                f"  Saved token from settings: {saved_token[:10]}... (length: {len(saved_token)})\n"
                f"  Received token: {hub_token[:10] if hub_token else None}... (length: {len(hub_token) if hub_token else 0})\n"
                f"  Mode match: {hub_mode == 'subscribe'}\n"
                f"  Token match: {hub_token == saved_token if hub_token and saved_token else False}",
                "Facebook Webhook Verification"
            )
        except Exception as e:
            frappe.log_error(f"Failed to get Facebook Settings: {str(e)}\n{frappe.get_traceback()}", "Facebook Webhook Verification")
            saved_token = None

        # Fallback to config if settings not available
        if not saved_token:
            saved_token = frappe.get_conf().get("facebook_webhook_verify_token") or "anansivarify"
            frappe.log_error(f"Using fallback token from config: {saved_token[:10]}...", "Facebook Webhook Verification")

        # Verify the request
        if hub_mode == "subscribe" and hub_token and hub_token == saved_token:
            frappe.log_error(
                f"Facebook Webhook Verification SUCCESS!\n"
                f"  Returning challenge: {hub_challenge}",
                "Facebook Webhook Verification"
            )
            return Response(hub_challenge or "", status=200, mimetype="text/plain")
        
        # Verification failed
        frappe.log_error(
            f"Facebook Webhook Verification FAILED!\n"
            f"  Expected mode: 'subscribe', got: {hub_mode}\n"
            f"  Expected token: {saved_token[:10]}..., got: {hub_token[:10] if hub_token else None}...\n"
            f"  Token match: {hub_token == saved_token if hub_token and saved_token else False}",
            "Facebook Webhook Verification"
        )
        return Response("Verification failed", status=403, mimetype="text/plain")

    # --- POST delivery ---
    if method == "POST":
        try:
            raw = req.get_data(as_text=True)
            frappe.log_error(f"Webhook POST received: {raw[:4000]}", "Facebook Webhook Payload")
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Facebook Webhook: could not read POST body")
            raw = None

        try:
            payload = json.loads(raw) if raw else {}
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Facebook Webhook: invalid JSON payload")
            payload = {}

        try:
            if payload.get("object") == "page":
                for entry in payload.get("entry", []):
                    for change in entry.get("changes", []):
                        if change.get("field") == "leadgen":
                            v = change.get("value") or {}
                            leadgen_id = v.get("leadgen_id") or v.get("lead_id") or v.get("id")
                            page_id = v.get("page_id") or entry.get("id")
                            if leadgen_id:
                                try:
                                    frappe.enqueue('erpnext_facebook.api.fetch_and_create_lead',
                                                   queue='long', timeout=600,
                                                   leadgen_id=leadgen_id, page_id=page_id)
                                except Exception:
                                    frappe.log_error(frappe.get_traceback(), "Facebook Webhook: enqueue failed")
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Facebook Webhook: processing error")

        return Response("EVENT_RECEIVED", status=200, mimetype="text/plain")

    return Response("Method not allowed", status=405, mimetype="text/plain")


def fetch_and_create_lead(leadgen_id, page_id=None):
    """
    Background job: fetch lead detail and create ERPNext Lead directly
    """
    # Create Integration Request for tracking
    request_log_data = {
        "leadgen_id": leadgen_id,
        "page_id": page_id,
        "reference_doctype": "Lead"
    }
    integration_request = None
    
    try:
        settings = frappe.get_single("Facebook Settings")
    except Exception:
        error_msg = "Missing Facebook Settings"
        frappe.log_error(error_msg, "Facebook Lead Ads")
        # Create Integration Request with error
        integration_request = create_request_log(
            data=frappe._dict(request_log_data),
            integration_type="Remote",
            service_name="Facebook Lead Ads",
            error=frappe._dict({"error": error_msg})
        )
        frappe.db.set_value('Integration Request', integration_request.name, 'status', 'Failed')
        return

    token = getattr(settings, "page_access_token", None)
    if not token:
        error_msg = "Missing page_access_token in Facebook Settings"
        frappe.log_error(error_msg, "Facebook Lead Ads")
        # Create Integration Request with error
        integration_request = create_request_log(
            data=frappe._dict(request_log_data),
            integration_type="Remote",
            service_name="Facebook Lead Ads",
            error=frappe._dict({"error": error_msg})
        )
        frappe.db.set_value('Integration Request', integration_request.name, 'status', 'Failed')
        return

    url = f"https://graph.facebook.com/{API_VERSION}/{leadgen_id}"
    params = {"access_token": token}

    # Create Integration Request before API call
    integration_request = create_request_log(
        data=frappe._dict(request_log_data),
        integration_type="Remote",
        service_name="Facebook Lead Ads"
    )
    frappe.db.set_value('Integration Request', integration_request.name, 'url', url)
    frappe.db.set_value('Integration Request', integration_request.name, 'status', 'Queued')

    try:
        r = requests.get(url, params=params, timeout=30)
    except Exception as e:
        error_msg = f"Network error fetching Facebook lead {leadgen_id}: {str(e)}"
        frappe.log_error(frappe.get_traceback(), error_msg)
        frappe.db.set_value('Integration Request', integration_request.name, 'status', 'Failed')
        frappe.db.set_value('Integration Request', integration_request.name, 'error', json.dumps({"error": error_msg}))
        return

    if r.status_code != 200:
        error_msg = f"Facebook Lead fetch failed ({leadgen_id}): {r.text}"
        frappe.log_error(error_msg, f"Facebook Lead fetch failed ({leadgen_id})")
        frappe.db.set_value('Integration Request', integration_request.name, 'status', 'Failed')
        frappe.db.set_value('Integration Request', integration_request.name, 'error', json.dumps({"error": error_msg, "status_code": r.status_code}))
        return

    lead_json = r.json()
    
    # Update Integration Request with successful API response
    frappe.db.set_value('Integration Request', integration_request.name, 'output', json.dumps(lead_json))

    # Create ERPNext Lead directly
    try:
        # Extract data from Facebook lead JSON
        fb_id = lead_json.get("id") or leadgen_id
        field_data = lead_json.get("field_data", [])
        
        # Prepare lead document
        lead_doc = {
            "doctype": "Lead",
            "lead_name": None,
            "email_id": None,
            "mobile_no": None,
            "source": "Facebook Lead Ad",
        }
        
        # Store facebook_lead_id if field exists
        if fb_id:
            try:
                lead_doc["facebook_lead_id"] = fb_id
            except Exception:
                # Field doesn't exist, store in description
                pass
        
        # Parse field_data
        description_parts = []
        for fd in field_data:
            name = fd.get("name")
            values = fd.get("values") or []
            value = values[0] if values else None
            if not value:
                continue
            
            if name in ("full_name", "name"):
                lead_doc["lead_name"] = value
            elif name in ("email", "email_address"):
                lead_doc["email_id"] = value
            elif name in ("phone_number", "phone"):
                lead_doc["mobile_no"] = value
            else:
                description_parts.append(f"{name}: {value}")
        
        # Fallback lead_name
        if not lead_doc.get("lead_name"):
            lead_doc["lead_name"] = f"Facebook Lead {fb_id}"
        
        # Add facebook_lead_id to description if custom field doesn't exist
        if fb_id and "facebook_lead_id" not in lead_doc:
            description_parts.insert(0, f"Facebook Lead ID: {fb_id}")
        
        # Merge description
        if description_parts:
            lead_doc["description"] = "\n".join(description_parts)
        
        # Check for duplicates
        try:
            if fb_id and frappe.db.exists({"doctype": "Lead", "facebook_lead_id": fb_id}):
                # Lead already exists
                frappe.db.set_value('Integration Request', integration_request.name, 'status', 'Cancelled')
                frappe.db.set_value('Integration Request', integration_request.name, 'output', 'Lead already exists')
                frappe.db.commit()
                return "Lead already exists"
        except Exception:
            # facebook_lead_id field might not exist, check by email instead
            if lead_doc.get("email_id"):
                existing = frappe.get_all("Lead", filters={"email_id": lead_doc["email_id"]}, limit=1)
                if existing:
                    frappe.db.set_value('Integration Request', integration_request.name, 'status', 'Cancelled')
                    frappe.db.set_value('Integration Request', integration_request.name, 'output', f'Lead with same email already exists: {existing[0].name}')
                    frappe.db.commit()
                    return "Lead already exists"
        
        # Create Lead
        new_lead = frappe.get_doc(lead_doc)
        new_lead.insert(ignore_permissions=True)
        frappe.db.commit()
        
        # Update Integration Request status to Completed
        frappe.db.set_value('Integration Request', integration_request.name, 'status', 'Completed')
        frappe.db.set_value('Integration Request', integration_request.name, 'reference_doctype', 'Lead')
        frappe.db.set_value('Integration Request', integration_request.name, 'reference_docname', new_lead.name)
        frappe.db.commit()
        
        return f"Lead created: {new_lead.name}"
        
    except Exception as e:
        error_msg = f"Failed to create Lead from Facebook: {str(e)}"
        frappe.log_error(frappe.get_traceback(), error_msg)
        frappe.db.set_value('Integration Request', integration_request.name, 'status', 'Failed')
        frappe.db.set_value('Integration Request', integration_request.name, 'error', json.dumps({"error": error_msg}))
        frappe.db.commit()
        return None


@frappe.whitelist(allow_guest=True)
def test_webhook_verification():
    """
    Test endpoint to simulate Facebook's webhook verification request.
    This helps verify the webhook is working correctly.
    Usage: /api/method/erpnext_facebook.api.test_webhook_verification?hub.mode=subscribe&hub.verify_token=YOUR_TOKEN&hub.challenge=test123
    """
    try:
        req = frappe.request
        hub_mode = frappe.form_dict.get("hub.mode")
        hub_token = frappe.form_dict.get("hub.verify_token")
        hub_challenge = frappe.form_dict.get("hub.challenge", "test_challenge_123")
        
        # Get saved token
        saved_token = None
        try:
            s = frappe.get_single("Facebook Settings")
            saved_token = getattr(s, "webhook_verify_token", None) or ""
            saved_token = saved_token.strip()
        except Exception:
            saved_token = frappe.get_conf().get("facebook_webhook_verify_token") or "anansivarify"
        
        result = {
            "received_mode": hub_mode,
            "received_token": hub_token,
            "received_challenge": hub_challenge,
            "saved_token_length": len(saved_token) if saved_token else 0,
            "token_match": hub_token == saved_token if hub_token and saved_token else False,
            "mode_match": hub_mode == "subscribe",
            "verification_status": "PASS" if (hub_mode == "subscribe" and hub_token == saved_token) else "FAIL",
            "webhook_url": f"{frappe.utils.get_url()}/api/method/erpnext_facebook.api.webhook"
        }
        
        return result
    except Exception:
        frappe.log_error(frappe.get_traceback(), "Facebook Webhook Test Error")
        return {"error": str(frappe.get_traceback())}


@frappe.whitelist()
def refresh_page_token(settings_name=None):
    """
    Server-side button method stub for refreshing page access token.
    Implementation depends on your OAuth flow:
    - Exchange short-lived token for long-lived token
    - Or refresh an existing long-lived token
    - Update settings.page_access_token and settings.token_expires_on
    
    This is a stub - implement based on your Facebook App OAuth flow.
    See: https://developers.facebook.com/docs/facebook-login/guides/access-tokens/get-long-lived
    """
    try:
        settings = frappe.get_single("Facebook Settings")
        # TODO: Implement token refresh/exchange logic here
        # Example flow:
        # 1. Use app_id and app_secret to exchange short-lived token
        # 2. Or refresh existing long-lived token
        # 3. Update settings.page_access_token and settings.token_expires_on
        # 4. settings.save()
        frappe.msgprint(_("Token refresh not yet implemented. See api.py for implementation details."))
    except Exception:
        frappe.log_error(frappe.get_traceback(), "Facebook Settings: refresh_page_token error")
        frappe.throw(_("Error refreshing token. See Error Log for details."))
