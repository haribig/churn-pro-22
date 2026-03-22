"""
ChurnMaster Pro — services/ai_service.py
=========================================
AI-powered Next Best Action generator.
Calls Google Gemini (default) or OpenAI to produce a personalised
retention strategy and email draft for a specific at-risk customer.

Config (.env):
  AI_BACKEND      = gemini | openai        (default: gemini)
  GEMINI_API_KEY  = AIza...
  OPENAI_API_KEY  = sk-...
"""

import os
import json
import logging
import urllib.request
import urllib.error

logger = logging.getLogger(__name__)

AI_BACKEND     = os.environ.get("AI_BACKEND",     "gemini").lower()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")


def generate_retention_strategy(
    customer_data: dict,
    churn_prob: float,
    risk: str,
    domain: str,
    reasons: list,
) -> dict:
    """
    Call the configured AI backend and return a retention strategy dict:
    {
        "strategy_summary": str,
        "email_subject":    str,
        "email_body":       str,
        "call_script":      str,
        "offer":            str,
        "urgency":          str,   # "Immediate" | "This week" | "This month"
    }
    Returns a fallback dict if the API is not configured or fails.
    """
    if not GEMINI_API_KEY and not OPENAI_API_KEY:
        return _fallback(churn_prob, risk, reasons)

    prompt = _build_prompt(customer_data, churn_prob, risk, domain, reasons)

    try:
        if AI_BACKEND == "openai" and OPENAI_API_KEY:
            raw = _call_openai(prompt)
        else:
            raw = _call_gemini(prompt)
        return _parse(raw)
    except Exception as exc:
        logger.error("AI service error: %s", exc)
        return _fallback(churn_prob, risk, reasons)


# ── Prompt builder ─────────────────────────────────────────────────────────

def _build_prompt(customer_data, churn_prob, risk, domain, reasons) -> str:
    reason_text = "\n".join(
        f"- {r.get('title','')}: {r.get('detail','')}" for r in (reasons or [])
    ) or "- No specific reasons detected"

    fields = "\n".join(f"  {k}: {v}" for k, v in customer_data.items())

    return f"""You are a senior customer retention specialist at a {domain} company.

A customer has been flagged by our ML churn prediction system.

CUSTOMER DATA:
{fields}

CHURN PROBABILITY: {churn_prob:.1f}%
RISK LEVEL: {risk}
DOMAIN: {domain}

TOP CHURN RISK FACTORS:
{reason_text}

Your task: Generate a personalised retention strategy. Be SPECIFIC — reference the actual numbers and risk factors above. Do NOT give generic advice.

Respond ONLY with a valid JSON object (no markdown, no backticks) with exactly these keys:
{{
  "strategy_summary": "2-3 sentence executive summary of what to do and why",
  "email_subject": "Subject line for a retention email to this customer",
  "email_body": "Full retention email body (3-4 paragraphs, warm and personal, reference their specific situation)",
  "call_script": "A 4-6 line phone call opening script for a retention agent",
  "offer": "The specific offer/incentive to make (be precise, e.g. '20% discount for 3 months')",
  "urgency": "Immediate"
}}

The urgency field must be one of: "Immediate", "This week", "This month".
Base urgency on churn probability: >70% = Immediate, 40-70% = This week, <40% = This month."""


# ── API callers ────────────────────────────────────────────────────────────

def _call_gemini(prompt: str) -> str:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}"
    )
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.7, "maxOutputTokens": 1024},
    }).encode()

    req = urllib.request.Request(
        url, data=payload,
        headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read())
    return data["candidates"][0]["content"]["parts"][0]["text"]


def _call_openai(prompt: str) -> str:
    payload = json.dumps({
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 1024,
        "temperature": 0.7,
    }).encode()

    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {OPENAI_API_KEY}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read())
    return data["choices"][0]["message"]["content"]


# ── Response parser ────────────────────────────────────────────────────────

def _parse(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    return json.loads(text.strip())


# ── Fallback (no API key configured) ──────────────────────────────────────

def _fallback(churn_prob: float, risk: str, reasons: list) -> dict:
    top = reasons[0]["title"] if reasons else "service experience"
    urgency = "Immediate" if churn_prob > 70 else "This week" if churn_prob > 40 else "This month"
    return {
        "strategy_summary": (
            f"This customer shows {risk} churn risk ({churn_prob:.1f}%). "
            f"Primary concern is {top}. Proactive outreach with a tailored offer "
            "is recommended to improve retention probability."
        ),
        "email_subject": f"We value you — a special offer just for you",
        "email_body": (
            "Dear Valued Customer,\n\nWe noticed you may not be fully satisfied with "
            "your current plan. We'd love the opportunity to make things right.\n\n"
            "As a gesture of appreciation, we'd like to offer you an exclusive discount "
            "on your account. Please don't hesitate to reach out to our customer success team.\n\n"
            "We truly value your business and hope to continue serving you.\n\nWarm regards,\nThe Team"
        ),
        "call_script": (
            "Hi, may I speak with [Customer Name]?\n"
            "This is [Agent Name] from customer success. I'm reaching out personally today "
            "because we really value your relationship with us.\n"
            "I wanted to check in and see if there's anything we can do to improve your experience.\n"
            "We have a special offer available exclusively for loyal customers like yourself..."
        ),
        "offer": "15% discount for the next 3 months + priority support",
        "urgency": urgency,
    }
