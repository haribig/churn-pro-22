# ChurnMaster Pro — Power BI Live Connection & Multi-Dataset Guide

---

## PART 1 — LIVE POWER BI CONNECTION

There are **three ways** to connect Power BI to your running Flask server, ordered easiest to most powerful.

---

### METHOD A: ChurnIQ Live Dashboard (No Power BI needed — instant)

This works right now, in your browser, no login or license required.

**Step 1 — Start the Flask server**
```
python app.py
```
Keep this terminal window open.

**Step 2 — Open the Live Dashboard**  
Open this file in your browser:
```
ChurnMaster_Pro/static/ChurnIQ_Dashboard.html
```
OR open your browser and go to `http://localhost:5000/dashboard` → click **"Open Live Dashboard"**.

**Step 3 — Click "Connect to localhost"**  
The dashboard auto-fetches `/api/powerbi_live` every 30 seconds.  
All charts, KPIs, and the predictions table update live as new predictions come in.

**The live API endpoint returns:**
```
http://localhost:5000/api/powerbi_live
```
Sample response:
```json
{
  "generated_at": "2026-02-26T10:30:00Z",
  "total_records": 142,
  "summary": { "total": 142, "churned": 41, "churn_rate": 28.9, "high_risk": 23 },
  "model": { "domain": "Telecom", "accuracy": 87.2 },
  "records": [
    { "id": 1, "timestamp": "2026-02-26T10:15:00", "prediction": 1,
      "probability": 78.4, "risk": "HIGH", "label": "Will Churn",
      "domain": "Telecom", "source": "single", "customer_id": "0001-XXXX" }
  ]
}
```

---

### METHOD B: Power BI Desktop (Direct live connection — recommended)

Power BI Desktop is **free to download**. It connects to your Flask server directly and re-fetches data every time you click Refresh.

**Step 1 — Download Power BI Desktop (free)**  
→ https://www.microsoft.com/en-us/power-bi/desktop

**Step 2 — Start your Flask server**
```
python app.py
```

**Step 3 — In Power BI Desktop: Get Data → Web**

```
Home → Get Data → Web → Basic
```

Paste this URL (the flat endpoint Power BI parses automatically):
```
http://localhost:5000/api/powerbi_live/records
```

Click **OK → Connect → Load**.

**Step 4 — In Power Query Editor: Convert to Table**

After loading, Power BI shows a **List** in the query.  
1. Click **"Convert to Table"** (top-left of Power Query ribbon)  
2. Click the **expand icon** on the `Column1` header  
3. Select all columns → **OK**  
4. Click **"Close & Apply"**

You now have a live table with columns:
| Column | Type | Example |
|---|---|---|
| id | Number | 142 |
| timestamp | DateTime | 2026-02-26T10:15:00 |
| date | Text | 2026-02-26 |
| hour | Text | 10 |
| prediction | Number | 1 (churn) or 0 (stay) |
| probability | Decimal | 78.4 |
| risk | Text | HIGH / MEDIUM / LOW |
| label | Text | Will Churn / Will Stay |
| will_churn | Number | 1 or 0 |
| will_stay | Number | 1 or 0 |
| domain | Text | Telecom / Banking / HR |
| source | Text | single / bulk |
| customer_id | Text | 0001-XXXX |
| username | Text | analyst |

**Step 5 — Build Power BI Visuals**

Drag these onto the canvas:
- **KPI Card** → Values: `will_churn` (Sum), `probability` (Average)
- **Donut Chart** → Legend: `risk`, Values: Count of `id`
- **Clustered Bar** → Axis: `label`, Values: Count of `id`
- **Line Chart** → X-axis: `date`, Values: Average of `probability`
- **Slicer** → Field: `risk` (filter the whole page)
- **Table** → Fields: `customer_id`, `label`, `risk`, `probability`, `timestamp`

**Step 6 — Refresh = live data**

Click **Home → Refresh** in Power BI Desktop at any time.  
It re-calls your Flask API and pulls the latest predictions. No file re-importing.

---

### METHOD C: Power BI Service with Scheduled Refresh (Cloud — automatic)

This lets Power BI automatically refresh your data on a schedule (every 30 min to 8× per day) without you clicking anything.

**The challenge:** Power BI Service runs in Microsoft's cloud and cannot reach `localhost`. You need to expose your server publicly.

#### Option C1 — ngrok (free, 5 minutes to set up)

**Step 1 — Install ngrok**
```
# Windows: download from ngrok.com → unzip → add to PATH
# Mac:     brew install ngrok
# Linux:   snap install ngrok
```

**Step 2 — Create a free ngrok account**  
→ https://ngrok.com → Sign up → copy your auth token

**Step 3 — Configure ngrok**
```
ngrok config add-authtoken YOUR_AUTH_TOKEN
```

**Step 4 — Start tunnel (while Flask is running)**
```
ngrok http 5000
```

ngrok gives you a URL like:  
```
https://abc123def456.ngrok-free.app
```

**Step 5 — Use this URL in Power BI Desktop**
```
https://abc123def456.ngrok-free.app/api/powerbi_live/records
```

**Step 6 — Publish to Power BI Service**  
In Power BI Desktop: `File → Publish → Publish to Power BI`  
Sign in with Microsoft account → choose workspace.

**Step 7 — Set scheduled refresh**  
In app.powerbi.com:  
Your dataset → **Settings** → **Scheduled refresh** → **On** → choose frequency  
Free plan: up to 8× per day. Pro/Premium: up to 48× per day (every 30 min).

---

#### Option C2 — Deploy to Railway (permanent free URL)

**Step 1 — Create free Railway account**  
→ https://railway.app

**Step 2 — New Project → Deploy from GitHub**  
Push your ChurnMaster_Pro folder to GitHub, then connect to Railway.  
Railway auto-detects Python and runs `python app.py`.

**Step 3 — Set environment variables in Railway dashboard**
```
SECRET_KEY=your_secret_key_here
POWERBI_TOKEN=your_powerbi_token_here
PORT=5000
```

**Step 4 — Get your permanent URL**  
Railway gives you `https://churnmaster-production.up.railway.app`  
Use this in Power BI Desktop and Service permanently.

---

### SECURING THE LIVE API ENDPOINT

By default, `/api/powerbi_live` is open (fine for localhost).  
For public servers, set a token:

**Step 1 — Add to `.env`:**
```
POWERBI_TOKEN=change_this_to_something_long_and_random_like_a_UUID
```

**Step 2 — Use token in Power BI URL:**
```
https://YOUR_SERVER/api/powerbi_live/records?token=change_this_to_something_long_and_random
```

Without the correct token, the server returns HTTP 401 Unauthorized.

---

### AVAILABLE API ENDPOINTS SUMMARY

| Endpoint | Use case |
|---|---|
| `/api/powerbi_live` | Full JSON: summary + model info + all records |
| `/api/powerbi_live/records` | **Flat array — use this in Power BI Desktop** |
| `/api/powerbi_live/summary` | KPI summary only (fast, lightweight) |
| `/api/stats` | Aggregate stats JSON |
| `/api/reload_model` | (POST) Hot-swap model after retraining |
| `/api/model_info` | Current model metadata |

---

---

## PART 2 — USING OTHER DATASETS

The `train.py` script trains the model on **any CSV file** in under 2 minutes.  
It auto-detects the domain (Telecom, Banking, HR, etc.) and the target column.

---

### The 3 Datasets Already Included

All 3 CSV files are in your project folder:

#### Dataset 1 — Telecom Churn (default, already trained)
- **File:** `customer_churn_prediction_dataset.csv`
- **Rows:** 7,043 customers
- **Target column:** `Churn` (Yes/No)
- **Features:** tenure, MonthlyCharges, Contract, InternetService, etc.
- **Retrain command:**
```
python train.py --csv customer_churn_prediction_dataset.csv --target Churn
```

#### Dataset 2 — Bank Customer Churn
- **File:** `Bank Customer Churn Prediction.csv`
- **Rows:** 10,000 bank customers
- **Target column:** `churn` (1/0)
- **Features:** credit_score, country, age, balance, products_number, active_member, etc.
- **Retrain command:**
```
python train.py --csv "Bank Customer Churn Prediction.csv" --target churn
```

#### Dataset 3 — IBM HR Employee Attrition
- **File:** `WA_Fn-UseC_-HR-Employee-Attrition.csv`
- **Rows:** 1,470 employees
- **Target column:** `Attrition` (Yes/No)
- **Features:** Age, Department, JobRole, OverTime, MonthlyIncome, YearsAtCompany, etc.
- **Retrain command:**
```
python train.py --csv "WA_Fn-UseC_-HR-Employee-Attrition.csv" --target Attrition
```

---

### Retraining Step-by-Step

**Step 1 — Open terminal in your project folder**
```
cd ChurnMaster_Pro
```

**Step 2 — Run train.py with your chosen dataset**
```
# Banking
python train.py --csv "Bank Customer Churn Prediction.csv" --target churn

# HR Attrition
python train.py --csv "WA_Fn-UseC_-HR-Employee-Attrition.csv" --target Attrition

# Any custom CSV (target auto-detected if omitted)
python train.py --csv your_data.csv --target YourChurnColumn
```

Training takes **1-3 minutes** and prints a report like:
```
═══════════════════════════════════════════════════════════
  ✅ Best model:  Random Forest
  ✅ Accuracy:    87.3%
  ✅ AUC-ROC:     92.1%
  ✅ Features:    28
  ✅ Domain:      Banking
  ✅ Dataset:     10,000 rows
═══════════════════════════════════════════════════════════
```

**Step 3 — Hot-reload the model without restarting Flask**  
In a new terminal (or via the Dashboard → Datasets → Hot-Reload button):
```
curl -X POST http://localhost:5000/api/reload_model
```
Response:
```json
{ "success": true, "domain": "Banking", "features": 28, "accuracy": 87.3 }
```

The live API now serves predictions using the Banking model.  
Power BI Desktop: click **Refresh** to pull the new domain label.

---

### Using Your Own Custom CSV

`train.py` works with ANY CSV that has a binary target column.  
Minimum requirements:
- At least **100 rows**
- At least **one binary column** (Yes/No, 0/1, True/False) as the target

**Example with your own data:**
```
python train.py --csv my_ecommerce_data.csv --target churned
```

If you don't specify `--target`, the script auto-detects the most likely column.

**Supported target column values:**
- `Yes` / `No`
- `1` / `0`
- `True` / `False`
- `Churn` / `Not Churn`
- Any binary string — the script normalizes automatically

---

### What Changes When You Switch Datasets

| Thing | Changes? | Notes |
|---|---|---|
| `/api/powerbi_live` endpoint | ✅ Yes | Domain label updates, features change |
| Power BI Desktop | ✅ Yes | Hit Refresh to see new domain |
| Dashboard KPIs | ✅ Yes | Auto-refreshes every 30s |
| `/predict` form (19 fields) | ⚠️ Telecom only | Pre-built for telecom features |
| Bulk CSV predictions | ✅ Yes | Adapts to new feature names |
| ChurnIQ Live Dashboard | ✅ Yes | Auto-adapts to any domain |

The `/predict` form is pre-built for the telecom dataset (19 specific fields).  
For banking/HR, use the API directly or the ChurnIQ Dashboard.

---

### Quick Reference Card

```
# START SERVER
python app.py

# LIVE API (Power BI Desktop pastes this URL)
http://localhost:5000/api/powerbi_live/records

# TRAIN ON DIFFERENT DATASET
python train.py --csv "Bank Customer Churn Prediction.csv" --target churn
python train.py --csv "WA_Fn-UseC_-HR-Employee-Attrition.csv" --target Attrition
python train.py --csv your_data.csv   # auto-detects target

# HOT-RELOAD MODEL (no server restart)
curl -X POST http://localhost:5000/api/reload_model

# EXPOSE PUBLICLY FOR POWER BI SERVICE
ngrok http 5000
# → use the https://xxxxx.ngrok-free.app URL in Power BI
```

---

*ChurnMaster Pro — Combined Professional Edition*  
*Combining customer_churn + ChurnIQ Pro with live Power BI integration*
