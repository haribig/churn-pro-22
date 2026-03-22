"""
ChurnMaster Pro — services/crm_service.py
==========================================
Push churn prediction results to external systems:
  • Slack  — webhook message to a channel
  • Google Sheets — append row via Sheets API v4

Config (.env):
  SLACK_WEBHOOK_URL   = https://hooks.slack.com/services/...
  GOOGLE_SHEET_ID     = 1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms
  GOOGLE_SERVICE_KEY  = path/to/service_account.json  (optional — see docs)
"""

import os
import json
import logging
import urllib.request
from datetime import datetime

logger = logging.getLogger(__name__)

SLACK_WEBHOOK_URL  = os.environ.get("SLACK_WEBHOOK_URL",  "")
GOOGLE_SHEET_ID    = os.environ.get("GOOGLE_SHEET_ID",    "")
GOOGLE_SERVICE_KEY = os.environ.get("GOOGLE_SERVICE_KEY", "")


# ══════════════════════════════════════════════════════════════════════════
#  SLACK
# ══════════════════════════════════════════════════════════════════════════

def push_to_slack(
    customer_id: str,
    churn_prob: float,
    risk: str,
    domain: str,
    reasons: list,
    predicted_by: str,
    app_url: str = "http://localhost:5000",
) -> dict:
    """
    Post a rich Slack message for a churn prediction.
    Returns {"success": True} or {"success": False, "error": str}.
    """
    if not SLACK_WEBHOOK_URL:
        return {"success": False, "error": "SLACK_WEBHOOK_URL not configured in .env"}

    color   = "#C0392B" if risk == "HIGH" else "#E67E22" if risk == "MEDIUM" else "#27AE60"
    emoji   = ":red_circle:" if risk == "HIGH" else ":large_yellow_circle:" if risk == "MEDIUM" else ":large_green_circle:"
    ts      = datetime.now().strftime("%Y-%m-%d %H:%M")
    reasons_text = "\n".join(f"• {r.get('title','')}" for r in (reasons or [])[:3]) or "No specific reasons"

    payload = {
        "attachments": [{
            "color": color,
            "blocks": [
                {
                    "type": "header",
                    "text": {"type": "plain_text", "text": f"{emoji} Churn Alert — {risk} Risk Detected"}
                },
                {
                    "type": "section",
                    "fields": [
                        {"type": "mrkdwn", "text": f"*Customer ID*\n{customer_id}"},
                        {"type": "mrkdwn", "text": f"*Churn Probability*\n{churn_prob:.1f}%"},
                        {"type": "mrkdwn", "text": f"*Risk Level*\n{risk}"},
                        {"type": "mrkdwn", "text": f"*Domain*\n{domain}"},
                        {"type": "mrkdwn", "text": f"*Predicted By*\n{predicted_by}"},
                        {"type": "mrkdwn", "text": f"*Time*\n{ts}"},
                    ]
                },
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": f"*Top Risk Factors:*\n{reasons_text}"}
                },
                {
                    "type": "actions",
                    "elements": [{
                        "type": "button",
                        "text": {"type": "plain_text", "text": "View in ChurnMaster"},
                        "url": f"{app_url}/history",
                        "style": "primary"
                    }]
                }
            ]
        }]
    }

    try:
        req = urllib.request.Request(
            SLACK_WEBHOOK_URL,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
        logger.info("Slack push OK: customer=%s risk=%s", customer_id, risk)
        return {"success": True}
    except Exception as exc:
        logger.error("Slack push failed: %s", exc)
        return {"success": False, "error": str(exc)}


# ══════════════════════════════════════════════════════════════════════════
#  GOOGLE SHEETS
# ══════════════════════════════════════════════════════════════════════════

def push_to_sheets(
    customer_id: str,
    churn_prob: float,
    risk: str,
    domain: str,
    prediction: str,
    reasons: list,
    predicted_by: str,
    input_data: dict,
) -> dict:
    """
    Append one row to a Google Sheet using the Sheets API v4.
    Uses a Google Service Account JSON key for authentication.

    Sheet columns (auto-created headers on first row):
    Timestamp | CustomerID | Prediction | ChurnProb% | Risk | Domain | TopReason | Analyst

    Returns {"success": True} or {"success": False, "error": str}.
    """
    if not GOOGLE_SHEET_ID:
        return {"success": False, "error": "GOOGLE_SHEET_ID not configured in .env"}
    if not GOOGLE_SERVICE_KEY or not os.path.exists(GOOGLE_SERVICE_KEY):
        return {"success": False, "error": "GOOGLE_SERVICE_KEY file not found — see .env setup"}

    try:
        token = _get_sheets_token()
    except Exception as exc:
        return {"success": False, "error": f"Auth failed: {exc}"}

    ts         = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    top_reason = reasons[0]["title"] if reasons else ""
    row        = [ts, customer_id, prediction, f"{churn_prob:.1f}%", risk, domain, top_reason, predicted_by]

    url     = f"https://sheets.googleapis.com/v4/spreadsheets/{GOOGLE_SHEET_ID}/values/Sheet1!A1:append?valueInputOption=USER_ENTERED"
    payload = json.dumps({"values": [row]}).encode()

    try:
        req = urllib.request.Request(
            url, data=payload,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
        logger.info("Sheets push OK: customer=%s", customer_id)
        return {"success": True, "sheet_url": f"https://docs.google.com/spreadsheets/d/{GOOGLE_SHEET_ID}"}
    except Exception as exc:
        logger.error("Sheets push failed: %s", exc)
        return {"success": False, "error": str(exc)}


def _get_sheets_token() -> str:
    """
    Obtain a short-lived OAuth2 token from a Google Service Account JSON key.
    Uses only stdlib — no google-auth library needed.
    """
    import time, base64, hashlib, hmac
    from urllib.parse import urlencode

    with open(GOOGLE_SERVICE_KEY) as f:
        sa = json.load(f)

    now    = int(time.time())
    header = base64.urlsafe_b64encode(json.dumps({"alg":"RS256","typ":"JWT"}).encode()).rstrip(b"=")
    claims = base64.urlsafe_b64encode(json.dumps({
        "iss":   sa["client_email"],
        "scope": "https://www.googleapis.com/auth/spreadsheets",
        "aud":   "https://oauth2.googleapis.com/token",
        "exp":   now + 3600,
        "iat":   now,
    }).encode()).rstrip(b"=")

    msg = header + b"." + claims

    # Sign with RSA private key using cryptography library
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        private_key = serialization.load_pem_private_key(
            sa["private_key"].encode(), password=None
        )
        sig = base64.urlsafe_b64encode(
            private_key.sign(msg, padding.PKCS1v15(), hashes.SHA256())
        ).rstrip(b"=")
    except ImportError:
        raise RuntimeError("pip install cryptography — needed for Google Sheets JWT signing")

    jwt_token = (msg + b"." + sig).decode()

    data = urlencode({
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "assertion":  jwt_token,
    }).encode()
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token", data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())["access_token"]
