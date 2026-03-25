You are extending an existing app: B2B Price Finder.app

---

## 🎯 Goal

Build a system that:

1. Checks item prices automatically (every 1 hour)
2. Works even when the app is NOT open (must run in background)
3. Notifies me when price changes

---

## 🧠 Core Behavior

- System runs every 1 hour
- For each tracked item:
  → fetch latest price
  → compare with previous price
  → if changed → send notification

---

## 🖥 UI Requirements

Create a UI where I can add multiple items to track.

Each item requires:

1. item_name  
2. source_type ("website" or "google_sheet")

---

## 🌐 CASE 1: Website Source

I will provide:

- URL
- ID
- Password
- Item name

### Example (REAL DATA — MUST WORK)

URL:
https://jaehwan0330.adminplus.co.kr/partner/?mod=product&actpage=prt.list

ID:
grantjw

PW:
Gr95an02?

Item:
"[N14] 가성비 천혜향 혼합과 3KG"

---

### Expected behavior:

1. Login to the website
2. Navigate to search page using:
https://jaehwan0330.adminplus.co.kr/partner/?mod=product&actpage=prt.list&searchval=천혜향

3. Find product:
"★천혜향 파격특가★"

4. Click into it

5. Extract price for item:
"[N14] 가성비 천혜향 혼합과 3KG"

6. But honestly it would even be better if you can grab the item and price of all "천혜향"in that link so that I can map by scrolling and you update the price of the chosen item. 
---

### Implementation requirements:

- Use Selenium (ChromeDriver)
- Handle login session
- Handle clicking into product
- Inspect DOM and extract correct price
- If element structure unclear → inspect and figure it out programmatically

---

## 📊 CASE 2: Google Sheets Source

Example:

https://docs.google.com/spreadsheets/d/1kIXcl9MEBsdWndSqo0isHr6veue1kel2rzhxV1ljDwM/edit?gid=0

- Use 4th sheet
- Data location: E434:F434

Expected:
- E = item name
- F = price

---

### Requirements:

- Fetch sheet data
- Validate:
  - correct format
  - value exists
- Extract price

---

## 🧠 Data Logic

Store for each item:

- last_price
- last_checked_time

On each run:
- compare new vs old
- if different → trigger notification

---

## 🔔 Notification

At minimum:
- Print log OR send email

If price changed:
→ clearly show:
- item name
- old price
- new price

---

## ⚠️ Critical Constraints

- MUST run in background (not UI dependent)
- MUST support multiple items
- MUST retry on scraping failure
- MUST log errors

---

## 🧪 Testing

- Test website scraping using the REAL example above
- Test Google Sheet extraction
- Test price change detection

---

## 🚀 Deliverable

- Working system
- Clear modular code
- Scheduler running every hour
- UI to input items