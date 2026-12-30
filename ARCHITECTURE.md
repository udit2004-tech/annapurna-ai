# Annapurna AI Pro v4 — Architecture & ER Diagram

Save Food. Share Hope. Build a Hunger-Free Future.

```mermaid
flowchart LR
  Browser[PWA browser<br/>Hindi/English, voice, offline shell] --> Flask[Flask app]
  Flask --> V1[app.py v1 routes]
  Flask --> V2[modules_v2.py]
  Flask --> Pro[modules_pro.py v3]
  Flask --> V4[modules_v4.py]
  V1 & V2 & Pro & V4 --> DB[(SQLite dev /<br/>PostgreSQL migration path)]
  Flask --> ML[scikit-learn forecast<br/>spoilage rules, matching, routing]
  Flask -. optional, key-gated .-> Ext[Google Maps / Twilio WhatsApp<br/>Firebase push / Razorpay]
```

```mermaid
erDiagram
  institutions ||--o{ users : has
  users ||--o{ donations : creates
  donations ||--o{ requests : receives
  donations ||--o{ assignments : delivered_by
  donations ||--o{ donation_images : has
  donations ||--o{ donation_temp_logs : logged
  donations ||--o{ favourites : saved_in
  inventory_batches ||--o| donations : rescue_source
  community_fridges ||--o{ fridge_records : records
  community_fridges ||--o{ fridge_temp_logs : monitored
  users ||--o{ food_rescue_events : creates
  users ||--o{ emergency_food_requests : raises
  users ||--o{ support_tickets : raises
  users ||--o{ recurring_donations : schedules
  users ||--o{ contribution_intents : intends
  users ||--o{ user_consents : grants
```

Production note: SQLite is the development database. For PostgreSQL,
port `database.py` table by table (plain SQL, no ORM); do not copy the
SQLite file. Back up the database file and `uploads/` daily; restore by
stopping the app, replacing the file, and restarting.
