"""
ChurnMaster Pro — services/email_service.py
============================================
Email alert service.  Supports two backends:

  1. SMTP   — any provider (Gmail, Outlook, corporate mail)
  2. SendGrid — recommended for production / bulk sends

Configuration (all in .env):
  EMAIL_BACKEND      = smtp | sendgrid
  EMAIL_FROM         = alerts@yourcompany.com
  ALERT_RECIPIENTS   = manager@co.com,cto@co.com   (comma-separated)
  ALERT_THRESHOLD    = HIGH   (HIGH | MEDIUM | LOW)

  # SMTP
  SMTP_HOST          = smtp.gmail.com
  SMTP_PORT          = 587
  SMTP_USER          = you@gmail.com
  SMTP_PASSWORD      = your_app_password

  # SendGrid
  SENDGRID_API_KEY   = SG.xxxxxxxxxx

Usage (inside routes.py):
  from services.email_service import maybe_send_churn_alert
  maybe_send_churn_alert(customer_id, risk, churn_prob, domain, username)
"""

import os
import logging
import smtplib
import threading
from email.mime.multipart import MIMEMultipart
from email.mime.text     import MIMEText
from datetime            import datetime

logger = logging.getLogger(__name__)

# ── Config from environment ────────────────────────────────────────────────
BACKEND          = os.environ.get("EMAIL_BACKEND",    "smtp").lower()
EMAIL_FROM       = os.environ.get("EMAIL_FROM",       "churnmaster@example.com")
ALERT_RECIPIENTS = [
    r.strip()
    for r in os.environ.get("ALERT_RECIPIENTS", "").split(",")
    if r.strip()
]
ALERT_THRESHOLD  = os.environ.get("ALERT_THRESHOLD",  "HIGH").upper()

SMTP_HOST        = os.environ.get("SMTP_HOST",    "smtp.gmail.com")
SMTP_PORT        = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER        = os.environ.get("SMTP_USER",    "")
SMTP_PASSWORD    = os.environ.get("SMTP_PASSWORD","")

SENDGRID_API_KEY = os.environ.get("SENDGRID_API_KEY", "")

# Risk level ordering — used to decide whether to fire an alert
_RISK_ORDER = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}


# ══════════════════════════════════════════════════════════════════════════
#  PUBLIC INTERFACE
# ══════════════════════════════════════════════════════════════════════════

def maybe_send_churn_alert(
    customer_id: str,
    risk: str,
    churn_prob: float,
    domain: str,
    predicted_by: str,
    extra_info: dict | None = None,
) -> None:
    """
    Fire an email alert if the risk level meets or exceeds ALERT_THRESHOLD.
    Runs in a background thread so it never slows down the HTTP response.

    Args:
        customer_id:  Customer or row identifier.
        risk:         "HIGH" | "MEDIUM" | "LOW"
        churn_prob:   Churn probability 0-100 (e.g. 87.4).
        domain:       "Bank" | "Telecom" | "HR"
        predicted_by: Username of the analyst who ran the prediction.
        extra_info:   Optional dict with any extra fields to show in the email.
    """
    if not ALERT_RECIPIENTS:
        logger.debug("Email alerts: no ALERT_RECIPIENTS configured — skipping.")
        return

    if _RISK_ORDER.get(risk, 0) < _RISK_ORDER.get(ALERT_THRESHOLD, 3):
        return  # risk level is below the configured threshold

    subject, html_body = _build_email(
        customer_id, risk, churn_prob, domain, predicted_by, extra_info or {}
    )

    # Fire-and-forget — never block the prediction response
    t = threading.Thread(
        target=_send,
        args=(subject, html_body),
        daemon=True,
    )
    t.start()
    logger.info(
        "Alert email queued: customer=%s  risk=%s  prob=%.1f%%  to=%s",
        customer_id, risk, churn_prob, ALERT_RECIPIENTS,
    )


def send_bulk_summary_alert(
    total: int,
    churned: int,
    high_risk: int,
    churn_rate: float,
    domain: str,
    uploaded_by: str,
) -> None:
    """
    Send a summary alert after a bulk CSV prediction job.
    Fires only when churn_rate exceeds ALERT_THRESHOLD logic
    (HIGH = any high-risk rows, MEDIUM = churn_rate > 20%).
    """
    if not ALERT_RECIPIENTS:
        return

    fire = False
    if ALERT_THRESHOLD == "HIGH"   and high_risk > 0:
        fire = True
    elif ALERT_THRESHOLD == "MEDIUM" and churn_rate > 20:
        fire = True
    elif ALERT_THRESHOLD == "LOW":
        fire = True

    if not fire:
        return

    subject = f"[ChurnMaster] Bulk Alert — {churned} churned out of {total} ({churn_rate:.1f}%)"
    html_body = _bulk_email_html(
        total, churned, high_risk, churn_rate, domain, uploaded_by
    )

    t = threading.Thread(target=_send, args=(subject, html_body), daemon=True)
    t.start()
    logger.info(
        "Bulk alert email queued: churned=%d/%d  high_risk=%d  by=%s",
        churned, total, high_risk, uploaded_by,
    )


# ══════════════════════════════════════════════════════════════════════════
#  EMAIL BUILDERS
# ══════════════════════════════════════════════════════════════════════════

def _risk_color(risk: str) -> str:
    return {"HIGH": "#C0392B", "MEDIUM": "#E67E22", "LOW": "#27AE60"}.get(risk, "#555")


def _build_email(
    customer_id, risk, churn_prob, domain, predicted_by, extra_info
) -> tuple[str, str]:
    color   = _risk_color(risk)
    ts      = datetime.now().strftime("%Y-%m-%d %H:%M")
    subject = f"[ChurnMaster] {risk} Churn Risk — Customer {customer_id} ({churn_prob:.1f}%)"

    # Build extra fields table rows
    extra_rows = "".join(
        f"<tr><td style='padding:6px 12px;color:#666;font-size:13px'>{k}</td>"
        f"<td style='padding:6px 12px;font-size:13px'>{v}</td></tr>"
        for k, v in extra_info.items()
    )

    html_body = f"""
<!DOCTYPE html>
<html>
<head><meta charset="UTF-8"></head>
<body style="margin:0;padding:0;background:#f4f4f4;font-family:Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f4f4f4;padding:32px 0;">
    <tr><td align="center">
      <table width="580" cellpadding="0" cellspacing="0"
             style="background:#fff;border-radius:8px;overflow:hidden;
                    box-shadow:0 2px 8px rgba(0,0,0,.08);">

        <!-- Header -->
        <tr><td style="background:{color};padding:24px 32px;">
          <h1 style="margin:0;color:#fff;font-size:20px;font-weight:600;">
            ⚠ {risk} Churn Risk Detected
          </h1>
          <p style="margin:6px 0 0;color:rgba(255,255,255,.85);font-size:14px;">
            ChurnMaster Pro · {ts}
          </p>
        </td></tr>

        <!-- KPI row -->
        <tr><td style="padding:28px 32px 8px;">
          <table width="100%" cellpadding="0" cellspacing="0">
            <tr>
              <td align="center" style="background:#fdf3f2;border-radius:6px;
                  padding:16px;width:33%;">
                <div style="font-size:28px;font-weight:700;color:{color}">
                  {churn_prob:.1f}%
                </div>
                <div style="font-size:12px;color:#888;margin-top:4px;">
                  Churn probability
                </div>
              </td>
              <td width="16"></td>
              <td align="center" style="background:#f5f5f5;border-radius:6px;
                  padding:16px;width:33%;">
                <div style="font-size:20px;font-weight:700;color:#333">
                  {risk}
                </div>
                <div style="font-size:12px;color:#888;margin-top:4px;">Risk level</div>
              </td>
              <td width="16"></td>
              <td align="center" style="background:#f5f5f5;border-radius:6px;
                  padding:16px;width:33%;">
                <div style="font-size:16px;font-weight:700;color:#333">{domain}</div>
                <div style="font-size:12px;color:#888;margin-top:4px;">Domain</div>
              </td>
            </tr>
          </table>
        </td></tr>

        <!-- Details table -->
        <tr><td style="padding:20px 32px;">
          <table width="100%" cellpadding="0" cellspacing="0"
                 style="border:1px solid #eee;border-radius:6px;overflow:hidden">
            <tr style="background:#fafafa;">
              <td style="padding:10px 12px;font-size:12px;font-weight:600;
                  color:#999;text-transform:uppercase;letter-spacing:.5px;">Field</td>
              <td style="padding:10px 12px;font-size:12px;font-weight:600;
                  color:#999;text-transform:uppercase;letter-spacing:.5px;">Value</td>
            </tr>
            <tr><td style="padding:8px 12px;color:#666;font-size:13px">
              Customer ID</td>
              <td style="padding:8px 12px;font-size:13px;font-weight:600">
              {customer_id}</td>
            </tr>
            <tr style="background:#fafafa">
              <td style="padding:8px 12px;color:#666;font-size:13px">Analyst</td>
              <td style="padding:8px 12px;font-size:13px">{predicted_by}</td>
            </tr>
            {extra_rows}
          </table>
        </td></tr>

        <!-- CTA -->
        <tr><td style="padding:8px 32px 28px;" align="center">
          <a href="http://localhost:5000/history"
             style="display:inline-block;background:{color};color:#fff;
                    text-decoration:none;padding:12px 28px;border-radius:6px;
                    font-size:14px;font-weight:600;">
            View in ChurnMaster Pro →
          </a>
        </td></tr>

        <!-- Footer -->
        <tr><td style="background:#f9f9f9;padding:16px 32px;border-top:1px solid #eee">
          <p style="margin:0;font-size:12px;color:#aaa;text-align:center;">
            This alert was generated automatically by ChurnMaster Pro.<br>
            Adjust thresholds in your <strong>.env</strong> file
            (ALERT_THRESHOLD, ALERT_RECIPIENTS).
          </p>
        </td></tr>

      </table>
    </td></tr>
  </table>
</body>
</html>
"""
    return subject, html_body


def _bulk_email_html(
    total, churned, high_risk, churn_rate, domain, uploaded_by
) -> str:
    stayed  = total - churned
    ts      = datetime.now().strftime("%Y-%m-%d %H:%M")
    color   = "#C0392B" if churn_rate > 40 else "#E67E22" if churn_rate > 20 else "#27AE60"
    return f"""
<!DOCTYPE html>
<html><head><meta charset="UTF-8"></head>
<body style="margin:0;padding:0;background:#f4f4f4;font-family:Arial,sans-serif;">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#f4f4f4;padding:32px 0;">
<tr><td align="center">
  <table width="580" cellpadding="0" cellspacing="0"
         style="background:#fff;border-radius:8px;overflow:hidden;
                box-shadow:0 2px 8px rgba(0,0,0,.08);">
    <tr><td style="background:{color};padding:24px 32px;">
      <h1 style="margin:0;color:#fff;font-size:20px;font-weight:600;">
        📊 Bulk Prediction Summary
      </h1>
      <p style="margin:6px 0 0;color:rgba(255,255,255,.85);font-size:14px;">
        ChurnMaster Pro · {ts} · Uploaded by {uploaded_by}
      </p>
    </td></tr>
    <tr><td style="padding:28px 32px;">
      <table width="100%" cellpadding="0" cellspacing="0">
        <tr>
          {"".join(
            f"<td align='center' style='background:#f5f5f5;border-radius:6px;padding:16px'>"
            f"<div style='font-size:26px;font-weight:700;color:{c}'>{v}</div>"
            f"<div style='font-size:12px;color:#888;margin-top:4px'>{l}</div></td>"
            f"<td width='12'></td>"
            for v, l, c in [
                (total,   "Total customers",  "#333"),
                (churned, "Will churn",        "#C0392B"),
                (stayed,  "Will stay",         "#27AE60"),
                (high_risk,"High risk",        "#E67E22"),
                (f"{churn_rate:.1f}%","Churn rate", color),
            ]
          )}
        </tr>
      </table>
    </td></tr>
    <tr><td style="padding:8px 32px 28px;" align="center">
      <a href="http://localhost:5000/history"
         style="display:inline-block;background:{color};color:#fff;
                text-decoration:none;padding:12px 28px;border-radius:6px;
                font-size:14px;font-weight:600;">
        View full results in ChurnMaster Pro →
      </a>
    </td></tr>
    <tr><td style="background:#f9f9f9;padding:16px 32px;border-top:1px solid #eee">
      <p style="margin:0;font-size:12px;color:#aaa;text-align:center;">
        Domain: {domain} · Auto-generated by ChurnMaster Pro
      </p>
    </td></tr>
  </table>
</td></tr>
</table>
</body></html>
"""


# ══════════════════════════════════════════════════════════════════════════
#  SENDER BACKENDS
# ══════════════════════════════════════════════════════════════════════════

def _send(subject: str, html_body: str) -> None:
    """Dispatch to the configured backend (SMTP or SendGrid)."""
    try:
        if BACKEND == "sendgrid":
            _send_sendgrid(subject, html_body)
        else:
            _send_smtp(subject, html_body)
    except Exception:
        logger.exception("Failed to send churn alert email")


def _send_smtp(subject: str, html_body: str) -> None:
    if not SMTP_USER or not SMTP_PASSWORD:
        logger.warning("SMTP not configured — set SMTP_USER and SMTP_PASSWORD in .env")
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = EMAIL_FROM
    msg["To"]      = ", ".join(ALERT_RECIPIENTS)
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.ehlo()
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(EMAIL_FROM, ALERT_RECIPIENTS, msg.as_string())

    logger.info("SMTP alert sent to %s", ALERT_RECIPIENTS)


def _send_sendgrid(subject: str, html_body: str) -> None:
    """Send via SendGrid REST API — no extra library needed, uses stdlib urllib."""
    import json
    import urllib.request

    if not SENDGRID_API_KEY:
        logger.warning("SendGrid not configured — set SENDGRID_API_KEY in .env")
        return

    payload = {
        "personalizations": [{"to": [{"email": r} for r in ALERT_RECIPIENTS]}],
        "from":    {"email": EMAIL_FROM},
        "subject": subject,
        "content": [{"type": "text/html", "value": html_body}],
    }

    req = urllib.request.Request(
        "https://api.sendgrid.com/v3/mail/send",
        data    = json.dumps(payload).encode(),
        headers = {
            "Authorization": f"Bearer {SENDGRID_API_KEY}",
            "Content-Type":  "application/json",
        },
        method = "POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        logger.info("SendGrid alert sent — status %d", resp.status)
