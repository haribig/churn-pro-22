"""
ChurnMaster Pro — services/report_service.py
=============================================
Generates a weekly PDF churn summary report and emails it.

Called by APScheduler every Friday at 08:00 (configured in app.py).
Can also be triggered manually via POST /api/reports/generate.

Dependencies:
  pip install reportlab apscheduler

Config (.env):
  REPORT_RECIPIENTS = manager@co.com,cto@co.com
  REPORT_DAY        = friday   (mon/tue/wed/thu/fri/sat/sun)
  REPORT_HOUR       = 8        (24h, server local time)
"""

import os
import io
import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

REPORT_RECIPIENTS = [
    r.strip()
    for r in os.environ.get("REPORT_RECIPIENTS",
                            os.environ.get("ALERT_RECIPIENTS", "")).split(",")
    if r.strip()
]
REPORT_DAY  = os.environ.get("REPORT_DAY",  "friday").lower()
REPORT_HOUR = int(os.environ.get("REPORT_HOUR", "8"))


# ══════════════════════════════════════════════════════════════════════════
#  PUBLIC ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════

def generate_and_send_report(app=None) -> dict:
    """
    Build a PDF report for the past 7 days and email it.
    Pass the Flask `app` instance so we can push an app context when called
    from the scheduler thread (which has no context by default).

    Returns {"success": True, "message": str} or {"success": False, "error": str}.
    """
    ctx = None
    if app is not None:
        ctx = app.app_context()
        ctx.push()

    try:
        from db import db_history, db_stats, db_trend, db_risk_distribution
        stats   = db_stats()
        history = db_history(limit=500)
        trend   = db_trend(days=7)
        risk_d  = db_risk_distribution()

        pdf_bytes = _build_pdf(stats, history, trend, risk_d)

        if not REPORT_RECIPIENTS:
            logger.warning("REPORT_RECIPIENTS not set — PDF generated but not sent")
            return {"success": True, "message": "PDF generated but no recipients configured"}

        _email_report(pdf_bytes, stats)
        logger.info("Weekly report sent to %s", REPORT_RECIPIENTS)
        return {"success": True, "message": f"Report sent to {', '.join(REPORT_RECIPIENTS)}"}

    except Exception as exc:
        logger.exception("Report generation failed")
        return {"success": False, "error": str(exc)}
    finally:
        if ctx:
            ctx.pop()


# ══════════════════════════════════════════════════════════════════════════
#  PDF BUILDER
# ══════════════════════════════════════════════════════════════════════════

def _build_pdf(stats: dict, history: list, trend: list, risk_dist: dict) -> bytes:
    try:
        from reportlab.lib.pagesizes  import A4
        from reportlab.lib.styles     import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units      import cm
        from reportlab.lib            import colors
        from reportlab.platypus       import (SimpleDocTemplate, Paragraph, Spacer,
                                               Table, TableStyle, HRFlowable)
        from reportlab.lib.enums      import TA_CENTER, TA_LEFT
    except ImportError:
        raise RuntimeError("reportlab not installed — run: pip install reportlab")

    buf    = io.BytesIO()
    doc    = SimpleDocTemplate(buf, pagesize=A4,
                               leftMargin=2*cm, rightMargin=2*cm,
                               topMargin=2*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    story  = []

    # ── Color palette ──────────────────────────────────────────────────
    RED    = colors.HexColor("#C0392B")
    AMBER  = colors.HexColor("#E67E22")
    GREEN  = colors.HexColor("#27AE60")
    DARK   = colors.HexColor("#1a1a2e")
    LIGHT  = colors.HexColor("#f8f9fa")
    BORDER = colors.HexColor("#dee2e6")

    h1  = ParagraphStyle("h1",  parent=styles["Heading1"],  fontSize=22, textColor=DARK,  spaceAfter=4)
    h2  = ParagraphStyle("h2",  parent=styles["Heading2"],  fontSize=14, textColor=DARK,  spaceAfter=6, spaceBefore=14)
    sub = ParagraphStyle("sub", parent=styles["Normal"],    fontSize=10, textColor=colors.HexColor("#6c757d"), spaceAfter=16)
    bod = ParagraphStyle("bod", parent=styles["Normal"],    fontSize=10, spaceAfter=6, leading=16)
    cen = ParagraphStyle("cen", parent=bod, alignment=TA_CENTER)

    now      = datetime.now()
    week_ago = now - timedelta(days=7)

    # ── Cover ─────────────────────────────────────────────────────────
    story.append(Spacer(1, 1*cm))
    story.append(Paragraph("🎯 ChurnMaster Pro", h1))
    story.append(Paragraph("Weekly Churn Intelligence Report", h1))
    story.append(Paragraph(
        f"Period: {week_ago.strftime('%d %b %Y')} — {now.strftime('%d %b %Y')}  ·  "
        f"Generated: {now.strftime('%d %b %Y %H:%M')}",
        sub
    ))
    story.append(HRFlowable(width="100%", thickness=1, color=BORDER, spaceAfter=16))

    # ── KPI summary table ──────────────────────────────────────────────
    story.append(Paragraph("Executive Summary", h2))

    churn_rate = stats.get("churn_rate", 0)
    kpi_data = [
        ["Metric", "Value", "Status"],
        ["Total predictions this week", str(stats.get("total", 0)), "—"],
        ["Customers flagged as churning", str(stats.get("churned", 0)),
         "⚠ High" if stats.get("churned", 0) > 10 else "✓ Normal"],
        ["Churn rate", f"{churn_rate:.1f}%",
         "⚠ High" if churn_rate > 30 else "✓ Normal"],
        ["HIGH risk customers", str(stats.get("high_risk", 0)),
         "🔴 Action needed" if stats.get("high_risk", 0) > 5 else "✓ Manageable"],
        ["MEDIUM risk customers", str(stats.get("med_risk", 0)), "—"],
        ["LOW risk customers", str(stats.get("low_risk", 0)), "✓ Healthy"],
        ["Avg churn probability", f"{stats.get('avg_prob', 0):.1f}%", "—"],
    ]

    kpi_style = TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0),  DARK),
        ("TEXTCOLOR",     (0, 0), (-1, 0),  colors.white),
        ("FONTNAME",      (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, 0),  10),
        ("FONTSIZE",      (0, 1), (-1, -1), 9),
        ("BACKGROUND",    (0, 1), (-1, -1), LIGHT),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.white, LIGHT]),
        ("GRID",          (0, 0), (-1, -1), 0.5, BORDER),
        ("ALIGN",         (1, 0), (1, -1),  "CENTER"),
        ("ALIGN",         (2, 0), (2, -1),  "CENTER"),
        ("TOPPADDING",    (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING",   (0, 0), (-1, -1), 10),
    ])

    kpi_table = Table(kpi_data, colWidths=[9*cm, 3.5*cm, 4.5*cm])
    kpi_table.setStyle(kpi_style)
    story.append(kpi_table)

    # ── Risk distribution ──────────────────────────────────────────────
    story.append(Paragraph("Risk Distribution", h2))
    total_preds = max(stats.get("total", 1), 1)

    risk_data = [["Risk Level", "Count", "Percentage", "Action Required"]]
    for level, key, color_hex, action in [
        ("HIGH",   "high_risk", "#C0392B", "Immediate outreach required"),
        ("MEDIUM", "med_risk",  "#E67E22", "Schedule follow-up this week"),
        ("LOW",    "low_risk",  "#27AE60", "Standard monitoring"),
    ]:
        cnt  = stats.get(key, 0)
        pct  = cnt / total_preds * 100
        risk_data.append([level, str(cnt), f"{pct:.1f}%", action])

    risk_table = Table(risk_data, colWidths=[3*cm, 2.5*cm, 3*cm, 8.5*cm])
    risk_table.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0),  DARK),
        ("TEXTCOLOR",     (0, 0), (-1, 0),  colors.white),
        ("FONTNAME",      (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, 0),  10),
        ("FONTSIZE",      (0, 1), (-1, -1), 9),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.white, LIGHT]),
        ("GRID",          (0, 0), (-1, -1), 0.5, BORDER),
        ("TOPPADDING",    (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING",   (0, 0), (-1, -1), 10),
    ]))
    story.append(risk_table)

    # ── Recent HIGH-risk customers ─────────────────────────────────────
    high_risk_rows = [r for r in history if r.get("risk") == "HIGH"][:10]
    if high_risk_rows:
        story.append(Paragraph("Top High-Risk Customers (Immediate Action Needed)", h2))
        hr_data = [["Customer ID", "Churn Prob", "Domain", "Source", "Analyst", "Timestamp"]]
        for r in high_risk_rows:
            hr_data.append([
                str(r.get("customer_id", "—"))[:20],
                f"{r.get('probability', 0):.1f}%",
                r.get("domain", "—"),
                r.get("source", "—"),
                r.get("username", "—"),
                str(r.get("timestamp", "—"))[:16],
            ])
        hr_table = Table(hr_data, colWidths=[3.5*cm, 2.5*cm, 2.5*cm, 2*cm, 3*cm, 3.5*cm])
        hr_table.setStyle(TableStyle([
            ("BACKGROUND",    (0, 0), (-1, 0),  RED),
            ("TEXTCOLOR",     (0, 0), (-1, 0),  colors.white),
            ("FONTNAME",      (0, 0), (-1, 0),  "Helvetica-Bold"),
            ("FONTSIZE",      (0, 0), (-1, 0),  9),
            ("FONTSIZE",      (0, 1), (-1, -1), 8),
            ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.HexColor("#fff5f5"), colors.white]),
            ("GRID",          (0, 0), (-1, -1), 0.5, BORDER),
            ("TOPPADDING",    (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING",   (0, 0), (-1, -1), 8),
        ]))
        story.append(hr_table)

    # ── Recommendations ────────────────────────────────────────────────
    story.append(Paragraph("Recommended Actions This Week", h2))
    recommendations = []
    if stats.get("high_risk", 0) > 0:
        recommendations.append(f"• Contact all {stats['high_risk']} HIGH-risk customers within 24 hours with a personalised retention offer.")
    if churn_rate > 30:
        recommendations.append(f"• Churn rate of {churn_rate:.1f}% is above the 30% threshold. Review pricing or service quality issues.")
    if stats.get("med_risk", 0) > 20:
        recommendations.append(f"• {stats['med_risk']} MEDIUM-risk customers should be scheduled for a check-in call this week.")
    if not recommendations:
        recommendations.append("• Churn levels are within normal range. Continue standard monitoring and engagement programmes.")

    for rec in recommendations:
        story.append(Paragraph(rec, bod))

    # ── Footer ─────────────────────────────────────────────────────────
    story.append(Spacer(1, 1*cm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=BORDER))
    story.append(Spacer(1, 0.3*cm))
    story.append(Paragraph(
        f"Generated automatically by ChurnMaster Pro · {now.strftime('%d %b %Y %H:%M')} · "
        "Adjust schedule in your .env file (REPORT_DAY, REPORT_HOUR)",
        ParagraphStyle("footer", parent=bod, fontSize=8, textColor=colors.HexColor("#adb5bd"), alignment=TA_CENTER)
    ))

    doc.build(story)
    return buf.getvalue()


# ══════════════════════════════════════════════════════════════════════════
#  EMAIL SENDER
# ══════════════════════════════════════════════════════════════════════════

def _email_report(pdf_bytes: bytes, stats: dict) -> None:
    """Send the PDF as an email attachment via the configured email backend."""
    import base64
    from services.email_service import EMAIL_FROM, BACKEND, ALERT_RECIPIENTS
    from services.email_service import SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SENDGRID_API_KEY

    recipients = REPORT_RECIPIENTS or ALERT_RECIPIENTS
    if not recipients:
        return

    now        = datetime.now()
    subject    = (
        f"[ChurnMaster] Weekly Report — {now.strftime('%d %b %Y')} "
        f"| Churn Rate: {stats.get('churn_rate', 0):.1f}% "
        f"| High Risk: {stats.get('high_risk', 0)}"
    )
    filename   = f"ChurnMaster_Report_{now.strftime('%Y%m%d')}.pdf"
    b64_pdf    = base64.b64encode(pdf_bytes).decode()

    html_body = f"""
<html><body style="font-family:Arial,sans-serif;color:#333">
<h2 style="color:#1a1a2e">📊 ChurnMaster Pro — Weekly Report</h2>
<p>Please find your weekly churn intelligence report attached.</p>
<table style="border-collapse:collapse;width:400px">
  <tr style="background:#1a1a2e;color:#fff">
    <th style="padding:8px 12px;text-align:left">Metric</th>
    <th style="padding:8px 12px;text-align:center">Value</th>
  </tr>
  <tr><td style="padding:7px 12px;border:1px solid #dee2e6">Total predictions</td>
      <td style="padding:7px 12px;border:1px solid #dee2e6;text-align:center">{stats.get('total',0)}</td></tr>
  <tr style="background:#f8f9fa">
      <td style="padding:7px 12px;border:1px solid #dee2e6">Churn rate</td>
      <td style="padding:7px 12px;border:1px solid #dee2e6;text-align:center">{stats.get('churn_rate',0):.1f}%</td></tr>
  <tr><td style="padding:7px 12px;border:1px solid #dee2e6">HIGH risk customers</td>
      <td style="padding:7px 12px;border:1px solid #dee2e6;text-align:center;color:#C0392B;font-weight:bold">{stats.get('high_risk',0)}</td></tr>
</table>
<br>
<p style="color:#666;font-size:12px">Generated automatically by ChurnMaster Pro. 
Adjust the schedule in your .env file (REPORT_DAY, REPORT_HOUR, REPORT_RECIPIENTS).</p>
</body></html>
"""

    if BACKEND == "sendgrid" and SENDGRID_API_KEY:
        import json, urllib.request
        payload = {
            "personalizations": [{"to": [{"email": r} for r in recipients]}],
            "from":    {"email": EMAIL_FROM},
            "subject": subject,
            "content": [{"type": "text/html", "value": html_body}],
            "attachments": [{"content": b64_pdf, "type": "application/pdf", "filename": filename}],
        }
        req = urllib.request.Request(
            "https://api.sendgrid.com/v3/mail/send",
            data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {SENDGRID_API_KEY}", "Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=15)
    else:
        import smtplib
        from email.mime.multipart import MIMEMultipart
        from email.mime.text      import MIMEText
        from email.mime.base      import MIMEBase
        from email               import encoders

        msg = MIMEMultipart()
        msg["Subject"] = subject
        msg["From"]    = EMAIL_FROM
        msg["To"]      = ", ".join(recipients)
        msg.attach(MIMEText(html_body, "html"))

        part = MIMEBase("application", "octet-stream")
        part.set_payload(pdf_bytes)
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", f'attachment; filename="{filename}"')
        msg.attach(part)

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as s:
            s.starttls()
            s.login(SMTP_USER, SMTP_PASSWORD)
            s.sendmail(EMAIL_FROM, recipients, msg.as_string())
