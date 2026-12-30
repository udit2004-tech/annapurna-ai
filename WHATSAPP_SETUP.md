# WhatsApp & Push Notifications Setup

## Current state (honest)
Without Twilio/Firebase configured, **all notifications are in-app only** (`/notifications`), and every event is logged in `notification_log` with status `in_app_only_whatsapp_not_configured`. Nothing is claimed as sent over WhatsApp.

## Twilio WhatsApp
1. Create a Twilio account → get Account SID + Auth Token → enable WhatsApp (sandbox first: `whatsapp:+14155238886`, then a WhatsApp Business sender after approval).
2. Approved message templates are required for business-initiated messages — create them in Twilio Console → Messaging → Content templates.
3. Configure:
```bash
TWILIO_ACCOUNT_SID=AC...
TWILIO_AUTH_TOKEN=...
TWILIO_WHATSAPP_FROM=whatsapp:+14155238886
```
4. Users opt in at **Notifications → Notification Preferences** (`/pro/notifications/preferences`). No WhatsApp message is sent without opt-in.
5. Delivery-status webhooks, retries and failure logs: implement in the Twilio webhook handler (documented here as remaining work — the `notification_log` table is the store for those statuses).

## Firebase Cloud Messaging (push)
1. Create a Firebase project → Cloud Messaging → service-account JSON.
2. Set `FIREBASE_CREDENTIALS` to the path of that JSON (never commit it).
3. Users opt in at the same preferences page. Without it, push stays off.

## Events covered
New donation, suitable NGO found, offer received/accepted, volunteer assigned, pickup reminder/completed, delivery completed, donation rejected, food-expiry alert, low-stock alert — all raise an in-app notification today; WhatsApp/push delivery follows the setup above.
