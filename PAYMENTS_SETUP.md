# Payments Setup — Razorpay (optional)

Food donation is always free. Financial contributions are optional.

1. Create a Razorpay account and complete KYC.
2. Dashboard → Settings → API Keys → generate a key pair (test mode first).
3. Set environment variables (never commit them):
   `RAZORPAY_KEY_ID=rzp_test_...` and `RAZORPAY_KEY_SECRET=...`
4. Restart the app. `/v4/contribute` will then show Razorpay as configured.
5. Before going live, implement order creation + webhook signature
   verification with your keys and test a full test-mode payment, refund
   and failed payment. Until that verification is done with real keys,
   contributions are recorded as `pending_gateway` intents only.

Never store card numbers, CVV, UPI PINs or net-banking credentials.
