# Google Maps Setup

## 1. Create the key
1. Go to Google Cloud Console → create/select a project → enable billing (a card is required; Google gives a monthly free credit — check current pricing in the console).
2. Enable only these APIs: **Maps JavaScript API**, **Routes API**, **Geocoding API**. Enable Places API only if you need it.
3. Credentials → Create API key (browser key).
4. Restrict it: Application restrictions → **HTTP referrers**, add your domain(s), e.g. `https://yourdomain.in/*` and `http://127.0.0.1:5000/*` for local testing. API restrictions → restrict to the APIs above.

## 2. Configure locally
```bash
cp .env.example .env
# edit .env:
GOOGLE_MAPS_API_KEY=your_browser_key_here
GOOGLE_MAPS_SERVER_KEY=your_server_key_here   # optional, server-side only, never in JS
```

## 3. Test
1. `./run.sh`, log in, open **Maps** (`/pro/maps`).
2. The Google map should load with donation (orange) and verified-NGO (green) markers.
3. Click a donation marker / the Directions link — it must open google.com/maps directions.

## 4. Fallback (no key)
Without `GOOGLE_MAPS_API_KEY` the same page renders the existing Leaflet map with the same real markers. Distances shown in matching are **straight-line (Haversine)**, never claimed as road distances, unless the Routes API returns a road distance.

## 5. Security
- Never commit `.env`. Never put the server key in JavaScript.
- The browser key must stay referrer-restricted; rotate it if it ever leaks.
