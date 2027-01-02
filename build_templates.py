"""Writes all Jinja templates. Run: python build_templates.py"""
import os
BASE = os.path.join(os.path.dirname(__file__), "templates")
os.makedirs(BASE, exist_ok=True)
T = {}

T["base.html"] = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{% block title %}Annapurna AI{% endblock %}</title>
<script src="https://cdn.tailwindcss.com"></script>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>body{font-family:ui-sans-serif,system-ui,sans-serif}</style></head>
<body class="bg-amber-50 text-stone-800 min-h-screen flex flex-col">
<header class="bg-emerald-900 text-white sticky top-0 z-40 shadow">
<div class="max-w-6xl mx-auto px-4 py-3 flex items-center justify-between">
<a href="/" class="text-xl font-bold">🍲 Annapurna <span class="text-amber-300">AI</span></a>
<button id="menuBtn" class="md:hidden px-3 py-1 border rounded" aria-label="Toggle navigation">☰</button>
<nav id="mainNav" class="hidden md:flex gap-4 text-sm items-center">
<a href="/#product" class="hover:text-amber-300">Product</a>
<a href="/#how" class="hover:text-amber-300">How It Works</a>
<a href="/#safety" class="hover:text-amber-300">Food Safety</a>
<a href="/#impact" class="hover:text-amber-300">Impact</a>
{% if user %}
<a href="/dashboard">Dashboard</a><a href="/marketplace">Marketplace</a>
<a href="/notifications">Notifications {% if unread %}({{ unread }}){% endif %}</a>
<a href="/profile">{{ user.name }}</a>
<form method="post" action="/logout" class="inline"><button class="bg-amber-500 text-stone-900 px-3 py-1 rounded font-semibold">Logout</button></form>
{% else %}
<a href="/login">Login</a><a href="/register" class="bg-amber-500 text-stone-900 px-3 py-1 rounded font-semibold">Get Started</a>
{% endif %}</nav></div>
<nav id="mobileNav" class="hidden md:hidden px-4 pb-3 flex flex-col gap-2 text-sm">
<a href="/#product">Product</a><a href="/#how">How It Works</a><a href="/#safety">Food Safety</a><a href="/#impact">Impact</a>
{% if user %}<a href="/dashboard">Dashboard</a><a href="/marketplace">Marketplace</a><a href="/notifications">Notifications</a><a href="/profile">Profile</a>
{% else %}<a href="/login">Login</a><a href="/register">Get Started</a>{% endif %}</nav></header>
<main class="flex-1 max-w-6xl w-full mx-auto px-4 py-6">
{% with msgs=get_flashed_messages(with_categories=true) %}{% for cat,msg in msgs %}
<div class="mb-3 px-4 py-3 rounded {% if cat=='error' %}bg-red-100 text-red-800{% else %}bg-emerald-100 text-emerald-900{% endif %}" role="alert">{{ msg }}</div>
{% endfor %}{% endwith %}
{% block content %}{% endblock %}</main>
<footer class="bg-stone-900 text-stone-300 text-sm py-6"><div class="max-w-6xl mx-auto px-4">
<p>Annapurna AI — reducing food waste by redistributing surplus food safely. Demonstration data is labelled as such; no partnerships, real-world statistics or testimonials are claimed.</p>
<p class="mt-1">Food safety guidance follows FSSAI hot/cold holding guidance (hot ≥ 60°C, cold ≤ 5°C). A checklist is a screening step, not a safety certification.</p></div></footer>
<script>
document.getElementById('menuBtn')?.addEventListener('click',()=>{document.getElementById('mobileNav').classList.toggle('hidden');});
// Loading state + prevent double submission on every form
document.querySelectorAll('form').forEach(f=>{f.addEventListener('submit',e=>{const b=f.querySelector('button[type=submit]');if(b&&!b.dataset.done){b.dataset.done='1';b.disabled=true;b.textContent='Working…';}});});
// Password visibility toggle (never submits the form)
document.querySelectorAll('[data-toggle-pw]').forEach(btn=>{btn.addEventListener('click',()=>{const i=document.getElementById(btn.dataset.togglePw);if(!i)return;i.type=i.type==='password'?'text':'password';btn.textContent=i.type==='password'?'👁 Show':'🙈 Hide';btn.setAttribute('aria-label',i.type==='password'?'Show password':'Hide password');});});
</script>
{% block scripts %}{% endblock %}</body></html>"""

T["index.html"] = """{% extends "base.html" %}{% block content %}
<section class="text-center py-10">
<h1 class="text-4xl md:text-5xl font-extrabold text-emerald-900">Surplus food, safely shared.</h1>
<p class="mt-4 text-lg max-w-2xl mx-auto">Annapurna AI forecasts canteen demand, screens surplus food for safety, and matches it to nearby NGOs — so good food feeds people, not bins.</p>
<div class="mt-6 flex gap-3 justify-center"><a href="/register" class="bg-amber-500 px-5 py-3 rounded font-bold">Get Started</a>
<a href="#product" class="bg-white border px-5 py-3 rounded font-bold">Explore Platform</a></div>
<p class="mt-3 text-sm text-stone-500">Demo dashboard preview below uses demonstration data, labelled as such.</p></section>
<section class="grid md:grid-cols-4 gap-4 my-6">
<div class="bg-white p-4 rounded shadow"><p class="text-2xl font-bold">{{ stats.delivered }}</p><p>Deliveries completed (demo data)</p></div>
<div class="bg-white p-4 rounded shadow"><p class="text-2xl font-bold">{{ "%.0f"|format(stats.kg or 0) }} kg</p><p>Food delivered (demo data)</p></div>
<div class="bg-white p-4 rounded shadow"><p class="text-2xl font-bold">{{ stats.institutions }}</p><p>Institutions on platform</p></div>
<div class="bg-white p-4 rounded shadow"><p class="text-2xl font-bold">{{ stats.users }}</p><p>Registered users</p></div></section>
<section id="product" class="bg-white rounded shadow p-6 my-6"><h2 class="text-2xl font-bold">Product</h2>
<p class="mt-2">Forecast demand with a RandomForest model, create surplus donations, pass a backend safety screening, list them in the marketplace, match recipients, and verify pickup and delivery — with notifications at every step.</p>
<p class="mt-2 text-sm">For: Institution Admins, Kitchen Managers, NGOs / Recipients, Volunteers, Sponsors and Super Admins. Each role has its own dashboard and permissions.</p></section>
<section id="how" class="bg-white rounded shadow p-6 my-6"><h2 class="text-2xl font-bold">How It Works</h2>
<ol class="list-decimal ml-6 mt-2 space-y-1"><li>Register and complete KYC verification.</li><li>Kitchen manager enters expected consumers and generates a forecast.</li><li>Surplus is listed as a donation and safety-screened.</li><li>Eligible food appears in the marketplace; NGOs request it.</li><li>The owner accepts a request; a volunteer picks up and delivers, with QR verification.</li><li>Analytics counts only completed deliveries as food saved.</li></ol></section>
<section id="safety" class="bg-white rounded shadow p-6 my-6"><h2 class="text-2xl font-bold">Food Safety</h2>
<p class="mt-2">Every donation needs a 10-point hygiene checklist, storage and temperature information, and allergen disclosure. Spoilage reports block redistribution. Hot food should be held at ≥ 60°C and cold food at ≤ 5°C (FSSAI guidance). A checklist never certifies food as safe.</p></section>
<section id="impact" class="bg-white rounded shadow p-6 my-6"><h2 class="text-2xl font-bold">Impact</h2>
<p class="mt-2">Impact is calculated only from completed deliveries in the database: delivered kilograms, and an estimated meal count using 1 meal ≈ 0.4 kg (labelled as an estimate). No real-world statistics are claimed on this page.</p></section>
{% endblock %}"""

T["error.html"] = """{% extends "base.html" %}{% block content %}
<div class="bg-white rounded shadow p-8 text-center"><h1 class="text-4xl font-bold">{{ code }}</h1>
<p class="mt-3">{{ message }}</p><a href="/" class="inline-block mt-4 bg-emerald-700 text-white px-4 py-2 rounded">Back to homepage</a></div>{% endblock %}"""

T["register.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Create your account</h1>
<div class="flex gap-2 flex-wrap mb-4">{% for r in ['institution_admin','kitchen_manager','ngo','volunteer','sponsor'] %}
<a href="/register?role={{ r }}" class="px-3 py-2 rounded border {% if role==r %}bg-emerald-700 text-white{% else %}bg-white{% endif %}">{{ ROLE_LABELS[r] }}</a>{% endfor %}</div>
{% if not role %}<p class="bg-white p-4 rounded shadow">Step 1 — choose an account type above. Super Admin is never available in public registration.</p>
{% else %}<form method="post" class="bg-white p-6 rounded shadow max-w-lg space-y-3">
<input type="hidden" name="role" value="{{ role }}">
<p class="text-sm text-stone-500">Step 2 — fields for {{ ROLE_LABELS[role] }} only. * Required.</p>
<label class="block">Full name *<input name="name" required class="w-full border rounded px-3 py-2" value="{{ form.name or '' }}"></label>
{% if errors.name %}<p class="text-red-700 text-sm">{{ errors.name }}</p>{% endif %}
<label class="block">Email *<input name="email" type="email" required class="w-full border rounded px-3 py-2" value="{{ form.email or '' }}"></label>
{% if errors.email %}<p class="text-red-700 text-sm">{{ errors.email }}</p>{% endif %}
{% if role in ['institution_admin','kitchen_manager','ngo'] %}
<label class="block">Organisation / institution name *<input name="org_name" required class="w-full border rounded px-3 py-2" value="{{ form.org_name or '' }}"></label>{% endif %}
{% if errors.org_name %}<p class="text-red-700 text-sm">{{ errors.org_name }}</p>{% endif %}
<label class="block">City<input name="city" class="w-full border rounded px-3 py-2" value="{{ form.city or 'Pune' }}"></label>
<label class="block">Phone<input name="phone" class="w-full border rounded px-3 py-2" value="{{ form.phone or '' }}"></label>
<label class="block">Password *<span class="flex gap-2"><input id="pw" name="password" type="password" required class="flex-1 border rounded px-3 py-2">
<button type="button" data-toggle-pw="pw" aria-label="Show password" class="border rounded px-2">👁 Show</button></span>
<span class="text-xs text-stone-500">8+ characters, upper-case, lower-case and a digit.</span></label>
{% if errors.password %}<p class="text-red-700 text-sm">{{ errors.password }}</p>{% endif %}
<label class="block">Confirm password *<input name="confirm" type="password" required class="w-full border rounded px-3 py-2"></label>
{% if errors.confirm %}<p class="text-red-700 text-sm">{{ errors.confirm }}</p>{% endif %}
<button type="submit" class="bg-emerald-700 text-white px-5 py-2 rounded font-bold">Create account</button>
<p class="text-sm">Already have an account? <a class="text-emerald-700 underline" href="/login">Log in</a></p></form>{% endif %}
{% endblock %}"""

T["login.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Log in</h1>
<form method="post" class="bg-white p-6 rounded shadow max-w-md space-y-3">
<label class="block">Email<input name="email" type="email" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Password<span class="flex gap-2"><input id="pw" name="password" type="password" required class="flex-1 border rounded px-3 py-2">
<button type="button" data-toggle-pw="pw" aria-label="Show password" class="border rounded px-2">👁 Show</button></span></label>
<button type="submit" class="bg-emerald-700 text-white px-5 py-2 rounded font-bold">Log in</button>
<p class="text-sm"><a class="text-emerald-700 underline" href="/forgot">Forgot password?</a> · <a class="text-emerald-700 underline" href="/register">Create an account</a></p>
<p class="text-xs text-stone-500">After 5 failed logins the account locks for 15 minutes. Suspended, rejected and pending accounts cannot log in.</p></form>
<p class="text-sm text-stone-500 mt-6">Public demo: data resets — do not enter real personal data. No demo accounts are provided; register your own account. Local demo seeding is opt-in only (see README).</p></div>
{% endblock %}"""

T["logout.html"] = """{% extends "base.html" %}{% block content %}
<div class="bg-white p-6 rounded shadow max-w-md"><h1 class="text-2xl font-bold">Log out?</h1>
<p class="mt-2">This ends your server session. Protected pages will ask you to log in again.</p>
<form method="post" class="mt-4 flex gap-3"><button class="bg-emerald-700 text-white px-4 py-2 rounded">Yes, log out</button>
<a href="/dashboard" class="border px-4 py-2 rounded">Cancel</a></form></div>{% endblock %}"""

T["forgot.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Forgot password</h1>
<form method="post" class="bg-white p-6 rounded shadow max-w-md space-y-3">
<label class="block">Registered email<input name="email" type="email" required class="w-full border rounded px-3 py-2"></label>
<button type="submit" class="bg-emerald-700 text-white px-5 py-2 rounded font-bold">Generate reset link</button></form>
{% if reset_link %}<div class="bg-amber-100 p-4 rounded mt-4"><p class="font-bold">Demo mode — no email was sent.</p>
<p>Use this reset link (valid 1 hour): <a class="underline break-all" href="{{ reset_link }}">{{ reset_link }}</a></p></div>{% endif %}
{% endblock %}"""

T["reset.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Set a new password</h1>
<form method="post" class="bg-white p-6 rounded shadow max-w-md space-y-3">
<label class="block">New password<input name="password" type="password" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Confirm password<input name="confirm" type="password" required class="w-full border rounded px-3 py-2"></label>
<button type="submit" class="bg-emerald-700 text-white px-5 py-2 rounded font-bold">Reset password</button></form>{% endblock %}"""

for name, html in T.items():
    with open(os.path.join(BASE, name), "w") as f:
        f.write(html)
print("part1 written:", len(T))

T2 = {}
T2["dashboard.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold">Welcome, {{ user.name }}</h1>
<p class="text-stone-600">{{ ROLE_LABELS[user.role] }}{% if inst %} · {{ inst.name }}{% endif %} · Status: {{ user.status }}</p>
{% if user.status != 'active' %}<div class="bg-amber-100 p-4 rounded mt-4">Your account is {{ user.status }}. Complete <a class="underline" href="/kyc">KYC verification</a> to activate it.</div>{% endif %}
<div class="grid md:grid-cols-3 gap-4 mt-6">
{% if user.role=='super_admin' %}
<div class="bg-white p-4 rounded shadow"><h2 class="font-bold">Institutions</h2>{% for i in institutions %}<p>{{ i.name }} ({{ i.type }})</p>{% else %}<p>No institutions yet.</p>{% endfor %}</div>
<div class="bg-white p-4 rounded shadow"><h2 class="font-bold">KYC awaiting review</h2>{% for k in kyc %}<p>{{ k.name }} — {{ k.status }}</p>{% else %}<p>No KYC awaiting review.</p>{% endfor %}</div>
<div class="bg-white p-4 rounded shadow"><h2 class="font-bold">Recent activity</h2>{% for a in issues %}<p class="text-sm">{{ a.action }} — {{ a.created_at }}</p>{% else %}<p>No activity yet.</p>{% endfor %}</div>
<a href="/admin" class="bg-emerald-700 text-white px-4 py-2 rounded text-center">Open Super Admin panel</a>
{% elif user.role in ['institution_admin','kitchen_manager'] %}
<div class="bg-white p-4 rounded shadow"><h2 class="font-bold">Pending requests</h2><p class="text-2xl">{{ pending }}</p></div>
<div class="bg-white p-4 rounded shadow"><h2 class="font-bold">Recent forecasts</h2>{% for f in forecasts %}<p>{{ f.food_item }} — {{ f.predicted_demand }} kg ({{ f.forecast_date }})</p>{% else %}<p>No forecasts yet.</p>{% endfor %}</div>
<div class="bg-white p-4 rounded shadow"><h2 class="font-bold">Active donations</h2>{% for d in donations %}<p>{{ d.food_name }} — {{ d.status }}</p>{% else %}<p>No donations yet.</p>{% endfor %}</div>
<div class="flex gap-2 flex-wrap"><a href="/forecast" class="bg-emerald-700 text-white px-4 py-2 rounded">Generate forecast</a>
<a href="/donations/new" class="bg-amber-500 px-4 py-2 rounded font-bold">Create donation</a>
<a href="/requests" class="border px-4 py-2 rounded bg-white">Review requests</a><a href="/analytics" class="border px-4 py-2 rounded bg-white">Analytics</a></div>
{% elif user.role=='ngo' %}
<div class="bg-white p-4 rounded shadow md:col-span-2"><h2 class="font-bold">Available eligible food</h2>{% for d in available %}<p><a class="underline" href="/donations/{{ d.id }}">{{ d.food_name }}</a> — {{ d.quantity }} {{ d.unit }} · pickup by {{ d.pickup_end }}</p>{% else %}<p>No eligible donations available right now.</p>{% endfor %}</div>
<div class="bg-white p-4 rounded shadow"><h2 class="font-bold">My requests</h2>{% for r in mine %}<p>{{ r.food_name }} — {{ r.status }}</p>{% else %}<p>No requests yet.</p>{% endfor %}</div>
<a href="/marketplace" class="bg-emerald-700 text-white px-4 py-2 rounded text-center">Browse marketplace</a>
{% elif user.role=='volunteer' %}
<div class="bg-white p-4 rounded shadow md:col-span-3"><h2 class="font-bold">Assigned tasks</h2>{% for t in tasks %}<p>{{ t.food_name }} — {{ t.status }} · {{ t.pickup_location }}</p>{% else %}<p>No assigned tasks.</p>{% endfor %}</div>
<a href="/tasks" class="bg-emerald-700 text-white px-4 py-2 rounded text-center">Open my tasks</a>
{% elif user.role=='sponsor' %}
<div class="bg-white p-4 rounded shadow"><h2 class="font-bold">Total contributed</h2><p class="text-2xl">₹{{ "%.0f"|format(sponsor.total_contributed if sponsor else 0) }}</p></div>
<div class="bg-white p-4 rounded shadow md:col-span-2"><h2 class="font-bold">Contributions</h2>{% for c in contributions %}<p>₹{{ c.amount }} → {{ c.inst_name }} ({{ c.created_at }})</p>{% else %}<p>No contributions yet.</p>{% endfor %}</div>
<a href="/sponsor" class="bg-emerald-700 text-white px-4 py-2 rounded text-center">Sponsor impact</a>
{% endif %}</div>
<div class="flex gap-2 flex-wrap mt-4"><a href="/marketplace" class="border bg-white px-4 py-2 rounded">Marketplace</a><a href="/map" class="border bg-white px-4 py-2 rounded">Map</a><a href="/recipes" class="border bg-white px-4 py-2 rounded">Zero-waste recipes</a><a href="/emergency" class="border bg-white px-4 py-2 rounded">Emergency banquet mode</a></div>
{% endblock %}"""

T2["profile.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">My profile</h1>
<div class="grid md:grid-cols-2 gap-4">
<form method="post" class="bg-white p-6 rounded shadow space-y-3">
<h2 class="font-bold">Edit profile</h2>
<label class="block">Name<input name="name" required value="{{ user.name }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Email<input name="email" type="email" required value="{{ user.email }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Phone<input name="phone" value="{{ user.phone or '' }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Address<input name="address" value="{{ user.address or '' }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">City<input name="city" value="{{ user.city or '' }}" class="w-full border rounded px-3 py-2"></label>
<p class="text-xs text-stone-500">Role ({{ ROLE_LABELS[user.role] }}) and institution permissions cannot be changed here. Changing email triggers re-verification.</p>
<button type="submit" class="bg-emerald-700 text-white px-4 py-2 rounded">Save profile</button></form>
<div class="space-y-4">
<form method="post" action="/profile/password" class="bg-white p-6 rounded shadow space-y-3">
<h2 class="font-bold">Change password</h2>
<label class="block">Current password<input name="current" type="password" required class="w-full border rounded px-3 py-2"></label>
<label class="block">New password<input name="new" type="password" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Confirm new password<input name="confirm" type="password" required class="w-full border rounded px-3 py-2"></label>
<button type="submit" class="bg-emerald-700 text-white px-4 py-2 rounded">Change password</button></form>
<div class="bg-white p-6 rounded shadow"><h2 class="font-bold">Verification status</h2>
<p>{% if kyc %}{{ kyc.status|replace('_',' ')|title }} — {{ kyc.org_name }}{% else %}No KYC application yet.{% endif %}</p>
<a class="underline text-emerald-700" href="/kyc">Open KYC</a></div>
<div class="bg-white p-6 rounded shadow"><h2 class="font-bold">Account activity</h2>
{% for a in activity %}<p class="text-sm">{{ a.created_at }} — {{ a.action }} {{ a.details }}</p>{% else %}<p>No activity recorded.</p>{% endfor %}</div>
</div></div>{% endblock %}"""

T2["kyc.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-2">KYC &amp; account verification</h1>
<p class="mb-4 text-sm">Status: <strong>{% if kyc %}{{ kyc.status|replace('_',' ')|title }}{% else %}Not started{% endif %}</strong>
{% if kyc and kyc.review_notes %} — Reviewer note: {{ kyc.review_notes }}{% endif %}</p>
<p class="mb-4 text-sm text-stone-600">Only an authorised reviewer (Super Admin) can approve. You can never approve your own application. Documents are stored privately and are not publicly accessible.</p>
<form method="post" enctype="multipart/form-data" class="bg-white p-6 rounded shadow max-w-lg space-y-3">
<label class="block">Organisation / institution name *<input name="org_name" required value="{{ kyc.org_name if kyc else user.name }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Organisation type<input name="org_type" value="{{ kyc.org_type if kyc else '' }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Address *<input name="address" required value="{{ kyc.address if kyc else (user.address or '') }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Operating area<input name="operating_area" value="{{ kyc.operating_area if kyc else '' }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Representative<input name="representative" value="{{ kyc.representative if kyc else user.name }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Registration number (where applicable)<input name="registration_no" value="{{ kyc.registration_no if kyc else '' }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Supporting documents (PDF / PNG / JPG, max 5 MB each)<input type="file" name="documents" multiple accept=".pdf,.png,.jpg,.jpeg" class="w-full border rounded px-3 py-2"></label>
<div class="flex gap-3"><button type="submit" name="action" value="submit" class="bg-emerald-700 text-white px-4 py-2 rounded">Submit for review</button>
<button type="submit" name="action" value="draft" class="border px-4 py-2 rounded">Save as draft</button></div></form>
{% endblock %}"""

T2["forecast.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">AI demand forecasting</h1>
<p class="text-sm mb-4">Model: RandomForestRegressor trained on synthetic demonstration history (1,200 rows, seed 42). No confidence percentage is shown — none is computed.</p>
<form method="post" class="bg-white p-6 rounded shadow max-w-lg space-y-3">
<label class="block">Food item *<input name="food_item" required value="Rice" class="w-full border rounded px-3 py-2"></label>
<label class="block">Food category *<select name="category" class="w-full border rounded px-3 py-2">{% for c in ['rice','dal','vegetables','bread','dairy','mixed'] %}<option>{{ c }}</option>{% endfor %}</select></label>
<label class="block">Meal type *<select name="meal_type" class="w-full border rounded px-3 py-2">{% for m in ['breakfast','lunch','dinner','snacks'] %}<option>{{ m }}</option>{% endfor %}</select></label>
<label class="block">Forecast date *<input name="forecast_date" type="date" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Expected consumers *<input name="expected_consumers" type="number" min="1" required value="200" class="w-full border rounded px-3 py-2"></label>
<label class="block">Day of week (0=Mon)<input name="day_of_week" type="number" min="0" max="6" value="4" class="w-full border rounded px-3 py-2"></label>
<label class="block">Historical consumption (kg, optional)<input name="historical_consumption" type="number" step="0.1" class="w-full border rounded px-3 py-2"></label>
<label class="block">Weather temperature (°C, optional)<input name="weather_temp" type="number" step="0.1" value="28" class="w-full border rounded px-3 py-2"></label>
<button type="submit" class="bg-emerald-700 text-white px-5 py-2 rounded font-bold">Generate Forecast</button>
<a href="/forecast/history" class="underline">View forecast history</a></form>
{% if result %}<div class="bg-white p-6 rounded shadow mt-6">
<h2 class="text-xl font-bold">Prediction — {{ result.food }} ({{ result.meal }}, {{ result.date }})</h2>
<p class="mt-2">Predicted demand: <strong>{{ result.predicted }} kg</strong></p>
<p>Recommended preparation: <strong>{{ result.recommended }} kg</strong></p>
<p>Estimated potential surplus: {{ result.surplus }} kg · Estimated shortage: {{ result.shortage }} kg</p>
<p class="text-sm mt-2">Model/data status: {{ result.status }}</p>
<p class="text-sm mt-2">Model: {{ result.meta.model_type }} · Training data: {{ result.meta.training_dataset }}</p>
<p class="text-sm mt-2">{{ result.reason }}</p>
<p class="text-sm mt-2 text-stone-600">Limitations: predictions use demonstration training data, not your real history. If no historical consumption is supplied, the result is labelled a demonstration prediction. Weather is a single temperature input, not a live feed.</p></div>{% endif %}
{% endblock %}"""

T2["forecast_history.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Forecast history — predicted vs actual</h1>
{% if mae is not none %}<p class="bg-white p-3 rounded shadow mb-4">Mean absolute error over {{ n_pairs }} record(s) with both values: <strong>{{ mae }} kg</strong>. Calculated only from records where both predicted and actual exist.</p>{% endif %}
{% if rows %}<div class="bg-white rounded shadow overflow-x-auto"><table class="w-full text-sm"><thead><tr class="text-left border-b"><th class="p-3">Date</th><th class="p-3">Food</th><th class="p-3">Predicted</th><th class="p-3">Actual</th><th class="p-3">Status</th><th class="p-3">Record actual</th></tr></thead><tbody>
{% for r in rows %}<tr class="border-b"><td class="p-3">{{ r.forecast_date }}</td><td class="p-3">{{ r.food_item }} ({{ r.meal_type }})</td><td class="p-3">{{ r.predicted_demand }} kg</td><td class="p-3">{{ r.actual_consumption if r.actual_consumption is not none else '—' }}</td><td class="p-3 text-xs">{{ r.model_status }}</td>
<td class="p-3"><form method="post" action="/forecast/{{ r.id }}/actual" class="flex gap-1"><input name="actual_consumption" type="number" step="0.1" min="0" required placeholder="kg" class="w-20 border rounded px-2 py-1"><button class="bg-emerald-700 text-white px-2 py-1 rounded text-xs">Save</button></form></td></tr>{% endfor %}
</tbody></table></div>{% else %}<div class="bg-white p-6 rounded shadow">No forecast history yet. <a class="underline" href="/forecast">Generate your first forecast</a>.</div>{% endif %}
{% endblock %}"""

T2["donation_new.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Create donation (surplus food)</h1>
<form method="post" class="bg-white p-6 rounded shadow max-w-lg space-y-3">
<label class="block">Food name *<input name="food_name" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Food category *<select name="category" class="w-full border rounded px-3 py-2">{% for c in ['rice','dal','vegetables','bread','dairy','mixed'] %}<option>{{ c }}</option>{% endfor %}</select></label>
<label class="block">Food type *<select name="food_type" class="w-full border rounded px-3 py-2">{% for t in ['veg','non-veg','vegan','jain'] %}<option>{{ t }}</option>{% endfor %}</select></label>
<label class="block">Quantity *<input name="quantity" type="number" step="0.1" min="0.1" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Unit<select name="unit" class="w-full border rounded px-3 py-2"><option>kg</option><option>portions</option><option>litres</option></select></label>
<label class="block">Portions (if known)<input name="portions" type="number" min="0" class="w-full border rounded px-3 py-2"></label>
<label class="block">Preparation date *<input name="prep_date" type="date" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Preparation time<input name="prep_time" type="time" class="w-full border rounded px-3 py-2"></label>
<label class="block">Storage method<input name="storage_method" placeholder="e.g. Hot holding / Refrigerated / Room temperature" class="w-full border rounded px-3 py-2"></label>
<label class="block">Temperature (°C, where relevant)<input name="temperature" type="number" step="0.1" class="w-full border rounded px-3 py-2"></label>
<label class="block">Packaging<input name="packaging" class="w-full border rounded px-3 py-2"></label>
<label class="block">Allergen information<input name="allergens" placeholder="e.g. Contains wheat, dairy" class="w-full border rounded px-3 py-2"></label>
<label class="block">Pickup location *<input name="pickup_location" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Available from<input name="pickup_start" type="datetime-local" class="w-full border rounded px-3 py-2"></label>
<label class="block">Pickup deadline *<input name="pickup_end" type="datetime-local" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Contact person<input name="contact_person" value="{{ user.name }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Special instructions<textarea name="instructions" class="w-full border rounded px-3 py-2"></textarea></label>
<button type="submit" class="bg-emerald-700 text-white px-5 py-2 rounded font-bold">Submit Donation</button></form>
<p class="text-sm mt-3">The donation is saved as Pending Safety Review and is not published as eligible until safety screening passes.</p>{% endblock %}"""

T2["safety.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-2">Food safety checklist — {{ d.food_name }}</h1>
<p class="text-sm mb-4">This checklist is a screening step, not a safety certification. Spoilage reports block redistribution. FSSAI guidance: hot food ≥ 60°C, cold food ≤ 5°C.</p>
<form method="post" class="bg-white p-6 rounded shadow max-w-lg space-y-3">
<label class="flex gap-2"><input type="checkbox" name="clean_area"> Clean preparation area</label>
<label class="flex gap-2"><input type="checkbox" name="suitable_containers"> Suitable containers</label>
<label class="flex gap-2"><input type="checkbox" name="packaging_ok"> Appropriate packaging</label>
<label class="block">Storage information<input name="storage_method" value="{{ d.storage_method or '' }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Preparation time<input name="prep_time" type="time" value="{{ d.prep_time or '' }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Temperature (°C)<input name="temperature" type="number" step="0.1" value="{{ d.temperature if d.temperature is not none else '' }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Safe transportation plan<textarea name="transport_plan" class="w-full border rounded px-3 py-2"></textarea></label>
<label class="block">Allergen disclosure<textarea name="allergen_disclosure" class="w-full border rounded px-3 py-2">{{ d.allergens or '' }}</textarea></label>
<label class="flex gap-2 text-red-700 font-semibold"><input type="checkbox" name="spoilage_observed"> Spoilage or contamination observed</label>
<label class="block">Responsible person confirmation *<input name="confirmed_by" required placeholder="Your full name" class="w-full border rounded px-3 py-2"></label>
<button type="submit" class="bg-emerald-700 text-white px-5 py-2 rounded font-bold">Submit safety review</button></form>{% endblock %}"""

T2["donation_detail.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold">{{ d.food_name }}</h1>
<p class="text-stone-600">{{ d.category }} · {{ d.food_type }} · {{ d.quantity }} {{ d.unit }} · {{ d.inst_name or '' }}</p>
<div class="grid md:grid-cols-2 gap-4 mt-4">
<div class="bg-white p-5 rounded shadow space-y-1">
<p><strong>Status:</strong> {{ d.status }} · <strong>Safety:</strong> {{ d.safety_status }}</p>
<p>Prepared: {{ d.prep_date }} {{ d.prep_time or '' }} · Storage: {{ d.storage_method or '—' }} · Temp: {{ d.temperature if d.temperature is not none else '—' }}°C</p>
<p>Packaging: {{ d.packaging or '—' }} · Allergens: {{ d.allergens or 'Not specified' }}</p>
<p>Pickup: {{ d.pickup_location }} · by {{ d.pickup_end }}</p>
<p>Contact: {{ d.contact_person or '' }} {{ d.contact_phone or '' }}</p>
<p>Instructions: {{ d.instructions or '—' }}</p>
{% if user.role in ['institution_admin','kitchen_manager'] and d.institution_id==user.institution_id %}
<a href="/donations/{{ d.id }}/safety" class="inline-block mt-2 border px-3 py-1 rounded bg-white">Safety checklist</a>
<a href="/matching/{{ d.id }}" class="inline-block mt-2 border px-3 py-1 rounded bg-white">View matching recipients</a>{% endif %}</div>
<div class="bg-white p-5 rounded shadow">
<h2 class="font-bold mb-2">Request this food</h2>
{% if user.role=='ngo' %}
{% if my_req %}<p>Your latest request: <strong>{{ my_req.status }}</strong> ({{ my_req.quantity }} {{ d.unit }})</p>
{% if my_req.status=='pending' %}<form method="post" action="/requests/{{ my_req.id }}/cancel" onsubmit="return confirm('Cancel this request?')"><button class="border px-3 py-1 rounded mt-2">Cancel request</button></form>{% endif %}
{% if my_req.status=='accepted' %}<form method="post" action="/requests/{{ my_req.id }}/confirm-receipt"><button class="bg-emerald-700 text-white px-3 py-1 rounded mt-2">Confirm receipt (after delivery)</button></form>{% endif %}
{% elif d.status in ['eligible','requested'] %}
<form method="post" action="/donations/{{ d.id }}/request" class="flex gap-2"><input name="quantity" type="number" step="0.1" min="0.1" max="{{ d.quantity }}" required placeholder="Quantity ({{ d.unit }})" class="border rounded px-3 py-2 w-40"><button class="bg-emerald-700 text-white px-4 py-2 rounded">Request Food</button></form>
{% else %}<p>This donation is not currently eligible ({{ d.status }}).</p>{% endif %}
{% else %}<p>Only verified NGO / Recipient accounts can request food.</p>{% endif %}
<h2 class="font-bold mt-4 mb-2">Requests</h2>
{% for r in reqs %}<p class="text-sm">{{ r.ngo_name }} — {{ r.quantity }} {{ d.unit }} — {{ r.status }}{% if r.reason %} ({{ r.reason }}){% endif %}</p>{% else %}<p class="text-sm">No requests yet.</p>{% endfor %}
<h2 class="font-bold mt-4 mb-2">Safety history</h2>
{% for c in checks %}<p class="text-sm">{{ c.created_at }} — {{ c.status }} — {{ c.notes or '' }}</p>{% else %}<p class="text-sm">No safety review yet.</p>{% endfor %}</div></div>
{% if matches %}<div class="bg-white p-5 rounded shadow mt-4"><h2 class="font-bold">Suggested recipients (matching)</h2>
{% for m in matches %}<p class="text-sm">{{ m.recipient.name }} — score {{ m.score }}/100 · {{ m.distance_km if m.distance_km is not none else 'distance unknown' }} km (straight-line) · {{ m.reasons|join(' ') }}</p>{% endfor %}</div>{% endif %}
{% endblock %}"""

T2["donations_list.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">My donations ({{ total }})</h1>
<form method="get" class="flex gap-2 flex-wrap mb-4 bg-white p-3 rounded shadow">
<input name="q" value="{{ q }}" placeholder="Search by food name" class="border rounded px-3 py-2">
<select name="status" class="border rounded px-3 py-2"><option value="">All statuses</option>{% for s in ['pending_safety','eligible','requested','accepted','picked_up','delivered','rejected_unsafe','info_needed'] %}<option {% if status==s %}selected{% endif %}>{{ s }}</option>{% endfor %}</select>
<select name="sort" class="border rounded px-3 py-2"><option value="newest" {% if sort=='newest' %}selected{% endif %}>Newest</option><option value="quantity" {% if sort=='quantity' %}selected{% endif %}>Quantity</option><option value="deadline" {% if sort=='deadline' %}selected{% endif %}>Pickup deadline</option></select>
<button class="bg-emerald-700 text-white px-4 py-2 rounded">Apply</button></form>
{% if rows %}<div class="space-y-2">{% for d in rows %}<div class="bg-white p-4 rounded shadow flex justify-between"><div><a class="font-bold underline" href="/donations/{{ d.id }}">{{ d.food_name }}</a><p class="text-sm">{{ d.quantity }} {{ d.unit }} · {{ d.status }} · {{ d.safety_status }} · by {{ d.pickup_end }}</p></div><a href="/donations/{{ d.id }}" class="underline text-sm">Details</a></div>{% endfor %}</div>
{% if pages>1 %}<div class="mt-4 flex gap-2">{% for p in range(1,pages+1) %}<a href="?page={{ p }}&q={{ q }}&status={{ status }}&sort={{ sort }}" class="border px-3 py-1 rounded bg-white {% if p==page %}font-bold{% endif %}">{{ p }}</a>{% endfor %}</div>{% endif %}
{% else %}<div class="bg-white p-6 rounded shadow">No donations match. <a class="underline" href="/donations/new">Create your first donation</a>.</div>{% endif %}
{% endblock %}"""

for name, html in T2.items():
    with open(os.path.join(BASE, name), "w") as f:
        f.write(html)
print("part2 written:", len(T2))

T3 = {}
T3["marketplace.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Donation marketplace — {{ total }} eligible</h1>
<form method="get" class="flex gap-2 flex-wrap mb-4 bg-white p-3 rounded shadow">
<input name="q" value="{{ q }}" placeholder="Search food name" class="border rounded px-3 py-2">
<select name="category" class="border rounded px-3 py-2"><option value="">All categories</option>{% for c in ['rice','dal','vegetables','bread','dairy','mixed'] %}<option {% if category==c %}selected{% endif %}>{{ c }}</option>{% endfor %}</select>
<select name="food_type" class="border rounded px-3 py-2"><option value="">All types</option>{% for t in ['veg','non-veg','vegan','jain'] %}<option {% if food_type==t %}selected{% endif %}>{{ t }}</option>{% endfor %}</select>
<input name="location" value="{{ location }}" placeholder="Location" class="border rounded px-3 py-2">
<select name="sort" class="border rounded px-3 py-2"><option value="deadline" {% if sort=='deadline' %}selected{% endif %}>Pickup deadline</option><option value="newest" {% if sort=='newest' %}selected{% endif %}>Newest</option><option value="quantity" {% if sort=='quantity' %}selected{% endif %}>Quantity</option></select>
<button class="bg-emerald-700 text-white px-4 py-2 rounded">Filter</button></form>
{% if rows %}<div class="grid md:grid-cols-2 gap-4">{% for d in rows %}
<div class="bg-white p-4 rounded shadow"><a class="font-bold text-lg underline" href="/donations/{{ d.id }}">{{ d.food_name }}</a>
<p class="text-sm">{{ d.quantity }} {{ d.unit }} · {{ d.food_type }} · {{ d.category }}</p>
<p class="text-sm">Prepared {{ d.prep_date }} · Storage: {{ d.storage_method or '—' }}</p>
<p class="text-sm">Pickup: {{ d.pickup_location }} · by {{ d.pickup_end }}</p>
<p class="text-sm">Safety: <strong>{{ d.safety_status }}</strong> · Status: {{ d.status }} · {{ d.inst_name or '' }}</p>
<a href="/donations/{{ d.id }}" class="inline-block mt-2 bg-emerald-700 text-white px-3 py-1 rounded text-sm">View Details</a></div>{% endfor %}</div>
{% if pages>1 %}<div class="mt-4 flex gap-2">{% for p in range(1,pages+1) %}<a href="?page={{ p }}&q={{ q }}&category={{ category }}&food_type={{ food_type }}&location={{ location }}&sort={{ sort }}" class="border px-3 py-1 rounded bg-white {% if p==page %}font-bold{% endif %}">{{ p }}</a>{% endfor %}</div>{% endif %}
{% else %}<div class="bg-white p-6 rounded shadow">No donations available right now. Try clearing the filters.</div>{% endif %}
{% endblock %}"""

T3["requests.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Donation requests</h1>
{% if rows %}<div class="space-y-2">{% for r in rows %}
<div class="bg-white p-4 rounded shadow"><p><strong>{{ r.food_name }}</strong> — {{ r.quantity }} · {{ r.status }}</p>
<p class="text-sm">{% if r.ngo_name %}{{ r.ngo_name }} · {% endif %}{{ r.pickup_location or '' }} · {{ r.created_at }}</p>
{% if r.reason %}<p class="text-sm">Reason: {{ r.reason }}</p>{% endif %}
<div class="flex gap-2 mt-2">
{% if user.role in ['institution_admin','kitchen_manager'] and r.status=='pending' %}
<form method="post" action="/requests/{{ r.id }}/accept"><button class="bg-emerald-700 text-white px-3 py-1 rounded">Accept</button></form>
<form method="post" action="/requests/{{ r.id }}/reject" class="flex gap-1"><input name="reason" placeholder="Reason (optional)" class="border rounded px-2 py-1"><button class="border px-3 py-1 rounded">Reject</button></form>{% endif %}
{% if user.role=='ngo' and r.status=='pending' %}<form method="post" action="/requests/{{ r.id }}/cancel" onsubmit="return confirm('Cancel this request?')"><button class="border px-3 py-1 rounded">Cancel</button></form>{% endif %}
{% if user.role=='ngo' and r.status=='accepted' %}<form method="post" action="/requests/{{ r.id }}/confirm-receipt"><button class="bg-emerald-700 text-white px-3 py-1 rounded">Confirm receipt</button></form>{% endif %}
</div></div>{% endfor %}</div>
{% else %}<div class="bg-white p-6 rounded shadow">No requests yet.</div>{% endif %}
{% endblock %}"""

T3["tasks.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Pickup &amp; delivery tasks</h1>
{% if rows %}<div class="space-y-3">{% for a in rows %}
<div class="bg-white p-4 rounded shadow"><p class="font-bold">{{ a.food_name }} — {{ a.quantity }} {{ a.unit }}</p>
<p class="text-sm">Pickup: {{ a.pickup_location }} · by {{ a.pickup_end }} · Contact: {{ a.contact_person or '' }} {{ a.contact_phone or '' }}</p>
<p class="text-sm">Instructions: {{ a.instructions or '—' }} · Status: <strong>{{ a.status }}</strong></p>
<div class="flex gap-2 flex-wrap mt-2">
{% if a.status=='assigned' %}<form method="post" action="/tasks/{{ a.id }}/accept"><button class="bg-emerald-700 text-white px-3 py-1 rounded">Accept assignment</button></form>{% endif %}
{% if a.status=='accepted' %}<form method="post" action="/tasks/{{ a.id }}/pickup"><button class="bg-emerald-700 text-white px-3 py-1 rounded">Confirm Pickup</button></form>{% endif %}
{% if a.status=='picked_up' %}<form method="post" action="/tasks/{{ a.id }}/deliver" class="flex gap-1 items-center"><input name="received_qty" type="number" step="0.1" min="0.1" required placeholder="Received kg" class="border rounded px-2 py-1 w-32"><label class="text-sm flex gap-1"><input type="checkbox" name="recipient_confirm" required> Recipient confirmed</label><button class="bg-emerald-700 text-white px-3 py-1 rounded">Confirm Delivery</button></form>{% endif %}
{% if a.status in ['accepted','picked_up'] %}<form method="post" action="/tasks/{{ a.id }}/fail" class="flex gap-1"><input name="notes" placeholder="What went wrong?" class="border rounded px-2 py-1"><button class="border px-3 py-1 rounded">Report failed pickup</button></form>{% endif %}
<a href="/tasks/{{ a.id }}/qr" class="border px-3 py-1 rounded">QR verification</a></div></div>{% endfor %}</div>
{% else %}<div class="bg-white p-6 rounded shadow">No assigned tasks.</div>{% endif %}
{% endblock %}"""

T3["qr.html"] = """{% extends "base.html" %}{% block content %}
<div class="bg-white p-6 rounded shadow max-w-md mx-auto text-center"><h1 class="text-2xl font-bold">QR verification — assignment #{{ a.id }}</h1>
<img src="{{ qr_path }}" alt="QR code for assignment verification" class="mx-auto my-4 w-56 h-56">
<p class="text-sm">Scan at handover. This is a real server-side, one-time, expiring token (expires {{ a.qr_expires }}). The token itself is stored only as a hash — scan the QR code to verify.</p></div>{% endblock %}"""

T3["verify.html"] = """{% extends "base.html" %}{% block content %}
<div class="bg-white p-6 rounded shadow max-w-md mx-auto text-center">
<h1 class="text-2xl font-bold">{% if ok is none %}Confirm verification{% elif ok %}✓ Verified{% else %}✗ Not verified{% endif %}</h1>
<p class="mt-3">{{ message }}</p>
{% if a %}<p class="mt-2 text-sm">{{ a.food_name }} — {{ a.quantity }} {{ a.unit }} · assignment #{{ a.id }} · status {{ a.status }}</p>{% endif %}
{% if confirm %}
<p class="text-sm mt-2">Opening this link does not use the code — only pressing Confirm below records its one-time use.</p>
<form method="post" action="/verify/{{ token }}" class="mt-3"><button class="bg-emerald-700 text-white px-5 py-2 rounded font-bold">Confirm verification</button></form>
{% endif %}
<a href="/" class="inline-block mt-4 underline">Back to homepage</a></div>{% endblock %}"""

T3["emergency.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Emergency banquet mode</h1>
<p class="text-sm mb-4">For large events with short notice. Safety screening is <strong>not</strong> bypassed — every item still needs its checklist.</p>
<form method="post" class="bg-white p-6 rounded shadow max-w-lg space-y-3">
<label class="block">Event name *<input name="name" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Date and time *<input name="event_date" type="datetime-local" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Food items (comma separated) *<input name="food_items" required placeholder="Rice, Dal, Vegetables" class="w-full border rounded px-3 py-2"></label>
<label class="block">Total quantity (kg) *<input name="quantity" type="number" step="0.1" min="0.1" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Pickup location<input name="pickup_location" class="w-full border rounded px-3 py-2"></label>
<label class="block">Contact<input name="contact" class="w-full border rounded px-3 py-2"></label>
<label class="block">Urgency<select name="urgency" class="w-full border rounded px-3 py-2"><option>high</option><option>critical</option><option>medium</option></select></label>
<button type="submit" class="bg-red-700 text-white px-5 py-2 rounded font-bold">Create emergency event</button></form>
<h2 class="font-bold mt-6 mb-2">Events</h2>
{% for e in events %}<div class="bg-white p-4 rounded shadow mb-2"><a class="font-bold underline" href="/emergency/{{ e.id }}">{{ e.name }}</a><p class="text-sm">{{ e.event_date }} · {{ e.urgency }} · {{ e.food_items }}</p></div>{% else %}<p>No emergency events yet.</p>{% endfor %}
{% endblock %}"""

T3["emergency_detail.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold">{{ ev.name }}</h1><p>{{ ev.event_date }} · Urgency: {{ ev.urgency }} · Pickup: {{ ev.pickup_location }} · Contact: {{ ev.contact }}</p>
<h2 class="font-bold mt-4 mb-2">Linked donation items &amp; distribution progress</h2>
{% for d in donations %}<div class="bg-white p-4 rounded shadow mb-2"><a class="underline font-bold" href="/donations/{{ d.id }}">{{ d.food_name }}</a><p class="text-sm">{{ d.quantity }} {{ d.unit }} · {{ d.status }} · {{ d.safety_status }}</p></div>{% else %}<p>No donation items.</p>{% endfor %}
{% endblock %}"""

T3["matching.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Recipient matching — {{ d.food_name }}</h1>
<p class="text-sm mb-4">Distances are straight-line (Haversine) distances, labelled as such. No real road routing is claimed.</p>
{% if ranked %}<div class="space-y-3">{% for m in ranked %}
<div class="bg-white p-4 rounded shadow"><p class="font-bold">{{ m.recipient.name }} — {{ m.score }}/100</p>
<p class="text-sm">Distance: {{ m.distance_km if m.distance_km is not none else 'unknown' }} km (straight-line)</p>
<ul class="list-disc ml-5 text-sm">{% for r in m.reasons %}<li>{{ r }}</li>{% endfor %}</ul></div>{% endfor %}</div>
{% else %}<div class="bg-white p-6 rounded shadow">No active NGO recipients to match.</div>{% endif %}
{% endblock %}"""

T3["analytics.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-2">Impact analytics</h1>
<p class="text-sm mb-4">Methodology: only <strong>completed deliveries</strong> count as food saved. Meals supported is an estimate: delivered kg ÷ {{ kg_per_meal }} kg per meal. No double-counting — each donation is counted once, by its final status.</p>
<form method="get" class="flex gap-2 flex-wrap mb-4 bg-white p-3 rounded shadow">
<label class="text-sm">From <input type="date" name="from" value="{{ f['from'] }}" class="border rounded px-2 py-1"></label>
<label class="text-sm">To <input type="date" name="to" value="{{ f['to'] }}" class="border rounded px-2 py-1"></label>
<select name="institution" class="border rounded px-2 py-1"><option value="">All institutions</option>{% for i in insts %}<option value="{{ i.id }}" {% if f.institution==i.id|string %}selected{% endif %}>{{ i.name }}</option>{% endfor %}</select>
<select name="category" class="border rounded px-2 py-1"><option value="">All categories</option>{% for c in ['rice','dal','vegetables','bread','dairy','mixed'] %}<option {% if f.category==c %}selected{% endif %}>{{ c }}</option>{% endfor %}</select>
<select name="meal_type" class="border rounded px-2 py-1"><option value="">All meal types</option>{% for m in ['breakfast','lunch','dinner','snacks'] %}<option {% if f.meal_type==m %}selected{% endif %}>{{ m }}</option>{% endfor %}</select>
<button class="bg-emerald-700 text-white px-4 py-1 rounded">Apply filters</button></form>
<div class="grid md:grid-cols-4 gap-4">
<div class="bg-white p-4 rounded shadow"><p class="text-2xl font-bold">{{ agg.offered }}</p><p>Food offered ({{ "%.0f"|format(agg.offered_kg or 0) }} kg)</p></div>
<div class="bg-white p-4 rounded shadow"><p class="text-2xl font-bold">{{ req.c }}</p><p>Food requested ({{ req.a }} accepted)</p></div>
<div class="bg-white p-4 rounded shadow"><p class="text-2xl font-bold">{{ agg.delivered }}</p><p>Completed deliveries ({{ "%.0f"|format(agg.delivered_kg or 0) }} kg saved)</p></div>
<div class="bg-white p-4 rounded shadow"><p class="text-2xl font-bold">~{{ meals }}</p><p>Estimated meals supported</p></div></div>
<div class="grid md:grid-cols-2 gap-4 mt-4">
<div class="bg-white p-4 rounded shadow"><h2 class="font-bold">Food category breakdown</h2>{% for c in cats %}<p>{{ c.category }} — {{ "%.0f"|format(c.kg) }} kg</p>{% else %}<p>No analytics data for these filters.</p>{% endfor %}</div>
<div class="bg-white p-4 rounded shadow"><h2 class="font-bold">Trend (last 14 days)</h2>{% for t in trend %}<p>{{ t.day }} — {{ "%.0f"|format(t.kg) }} kg offered</p>{% else %}<p>No trend data yet.</p>{% endfor %}</div></div>
{% endblock %}"""

T3["map.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-2">Map — donations &amp; recipients</h1>
<p class="text-sm mb-4">Leaflet map. Coordinates are labelled demonstration coordinates unless a user entered real ones. No real NGO locations are invented.</p>
<div id="map" class="rounded shadow" style="height:480px"></div>
{% endblock %}{% block scripts %}
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const map=L.map('map').setView([18.5204,73.8567],12);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'© OpenStreetMap contributors'}).addTo(map);
fetch('/api/map-data').then(r=>r.json()).then(d=>{
 d.donations.forEach(x=>{L.marker([x.lat,x.lng]).addTo(map).bindPopup(`<b>${x.food_name}</b><br>${x.quantity} ${x.unit}<br>${x.pickup_location}<br><a href="/donations/${x.id}">View donation</a>`);});
 d.recipients.forEach(x=>{L.marker([x.lat,x.lng]).addTo(map).bindPopup(`<b>${x.name}</b><br>Recipient · ${x.city||''}`);});
 if(!d.donations.length&&!d.recipients.length){L.marker([18.5204,73.8567]).addTo(map).bindPopup('No eligible donations on the map right now.');}
});</script>{% endblock %}"""

T3["sponsor.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Sponsor impact</h1>
<p class="text-sm mb-4">Impact is calculated from completed deliveries funded at supported institutions. No government certification or official CSR recognition is claimed.</p>
{% if user.role=='sponsor' %}
<form method="post" class="bg-white p-6 rounded shadow max-w-lg space-y-3 mb-4">
<label class="block">Organisation name<input name="org_name" value="{{ sponsor.org_name if sponsor else user.name }}" class="w-full border rounded px-3 py-2"></label>
<label class="block">Institution to support<select name="institution_id" class="w-full border rounded px-3 py-2">{% for i in insts %}<option value="{{ i.id }}">{{ i.name }}</option>{% endfor %}</select></label>
<label class="block">Amount (₹) *<input name="amount" type="number" step="1" min="1" required class="w-full border rounded px-3 py-2"></label>
<label class="block">Note<input name="note" class="w-full border rounded px-3 py-2"></label>
<button type="submit" class="bg-emerald-700 text-white px-4 py-2 rounded">Record contribution</button></form>{% endif %}
<h2 class="font-bold mb-2">Contribution records</h2>
{% for c in contribs %}<div class="bg-white p-4 rounded shadow mb-2"><p>₹{{ c.amount }} → {{ c.inst_name }} · {{ c.created_at }}</p><a class="underline text-sm" href="/certificate/{{ c.id }}">View / verify certificate</a></div>{% else %}<p>No contributions yet.</p>{% endfor %}
{% endblock %}"""

T3["certificate.html"] = """{% extends "base.html" %}{% block content %}
<div class="bg-white p-8 rounded shadow max-w-lg mx-auto text-center">
<h1 class="text-2xl font-bold">Certificate of Contribution</h1>
<p class="mt-4">This page genuinely verifies contribution #{{ c.id }} on the Annapurna AI server.</p>
<p class="mt-2"><strong>{{ c.org_name }}</strong> contributed <strong>₹{{ c.amount }}</strong> to <strong>{{ c.inst_name or 'Annapurna AI' }}</strong> on {{ c.created_at }}.</p>
<p class="text-sm mt-3">This is a demonstration certificate. It is not a government certification or official CSR recognition.</p></div>{% endblock %}"""

T3["recipes.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-2">Zero-waste recipe generator</h1>
<p class="text-sm mb-4">Rule-based engine — it matches a small built-in recipe catalogue by ingredient overlap. No external AI service is connected.</p>
<form method="post" class="bg-white p-6 rounded shadow max-w-lg space-y-3">
<label class="block">Available ingredients (comma separated) *<input name="ingredients" required value="{{ ingredients }}" placeholder="rice, vegetables, dal" class="w-full border rounded px-3 py-2"></label>
<label class="block">Dietary preference<select name="dietary" class="w-full border rounded px-3 py-2">{% for d in ['any','veg','vegan','non-veg'] %}<option {% if dietary==d %}selected{% endif %}>{{ d }}</option>{% endfor %}</select></label>
<button type="submit" class="bg-emerald-700 text-white px-4 py-2 rounded">Generate Recipe</button></form>
{% if results %}<div class="space-y-3 mt-4">{% for r in results %}
<div class="bg-white p-4 rounded shadow"><h2 class="font-bold">{{ r.name }} — {{ r.match_pct }}% of its ingredients supplied · ~{{ r.time_min }} min</h2>
<p class="text-sm">Uses your: {{ r.used|join(', ') }} · Still needed: {{ r.missing|join(', ') or 'nothing' }}</p>
<p class="text-sm">Ingredients: {{ r.ingredients|join(', ') }}</p>
<ol class="list-decimal ml-5 text-sm">{% for s in r.steps %}<li>{{ s }}</li>{% endfor %}</ol>
<p class="text-sm text-red-700">Allergen caution: {{ r.allergens }}</p></div>{% endfor %}</div>{% endif %}
{% endblock %}"""

T3["notifications.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Notifications</h1>
<form method="post" action="/notifications/read-all" class="mb-3"><button class="border bg-white px-3 py-1 rounded">Mark all as read</button></form>
{% if rows %}<div class="space-y-2">{% for n in rows %}
<div class="bg-white p-4 rounded shadow {% if not n.is_read %}border-l-4 border-amber-500{% endif %}">
<p class="font-bold">{{ n.title }}</p><p class="text-sm">{{ n.body }}</p><p class="text-xs text-stone-500">{{ n.created_at }}{% if n.link %} · <a class="underline" href="{{ n.link }}">Open record</a>{% endif %}</p>
{% if not n.is_read %}<form method="post" action="/notifications/read/{{ n.id }}"><button class="text-sm underline mt-1">Mark as read</button></form>{% endif %}</div>{% endfor %}</div>
{% else %}<div class="bg-white p-6 rounded shadow">No notifications.</div>{% endif %}
{% endblock %}"""

T3["admin.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Super Admin panel</h1>
<h2 class="font-bold mt-4 mb-2">Verification requests</h2>
{% for k in kyc %}<div class="bg-white p-4 rounded shadow mb-2"><p><strong>{{ k.name }}</strong> ({{ k.email }}) — {{ k.org_name }} — <strong>{{ k.status }}</strong></p>
<form method="post" action="/admin/kyc/{{ k.id }}/review" class="flex gap-2 mt-2 flex-wrap">
<input name="notes" placeholder="Review notes" class="border rounded px-2 py-1">
<button name="action" value="approved" class="bg-emerald-700 text-white px-3 py-1 rounded">Approve</button>
<button name="action" value="rejected" class="bg-red-700 text-white px-3 py-1 rounded">Reject</button>
<button name="action" value="info_required" class="border px-3 py-1 rounded">Request more info</button>
<button name="action" value="under_review" class="border px-3 py-1 rounded">Mark under review</button></form></div>{% else %}<p>No KYC applications.</p>{% endfor %}
<h2 class="font-bold mt-4 mb-2">Users</h2>
{% for u in users %}<div class="bg-white p-3 rounded shadow mb-2 flex justify-between"><p>{{ u.name }} — {{ u.email }} · {{ u.role }} · {{ u.status }}</p>
{% if u.role!='super_admin' %}<form method="post" action="/admin/users/{{ u.id }}/suspend" onsubmit="return confirm('Suspend this user?')"><button class="border px-2 py-1 rounded text-sm">Suspend</button></form>{% endif %}</div>{% endfor %}
<h2 class="font-bold mt-4 mb-2">Institutions</h2>
{% for i in institutions %}<p class="bg-white p-3 rounded shadow mb-2">{{ i.name }} — {{ i.type }} · {{ i.city }}</p>{% else %}<p>No institutions.</p>{% endfor %}
<h2 class="font-bold mt-4 mb-2">Recent audit log</h2>
{% for a in audit %}<p class="text-sm">{{ a.created_at }} — {{ a.action }} {{ a.details }}</p>{% else %}<p>No audit entries.</p>{% endfor %}
{% endblock %}"""

T3["institutions.html"] = """{% extends "base.html" %}{% block content %}
<h1 class="text-3xl font-bold mb-4">Institutions ({{ total }})</h1>
<form method="get" class="flex gap-2 mb-4"><input name="q" value="{{ q }}" placeholder="Search institution" class="border rounded px-3 py-2 bg-white"><button class="bg-emerald-700 text-white px-4 py-2 rounded">Search</button></form>
{% for i in rows %}<div class="bg-white p-4 rounded shadow mb-2"><p class="font-bold">{{ i.name }}</p><p class="text-sm">{{ i.type }} · {{ i.city }} · {{ i.address or '' }}</p></div>{% else %}<div class="bg-white p-6 rounded shadow">No institutions found.</div>{% endfor %}
{% if pages>1 %}<div class="mt-4 flex gap-2">{% for p in range(1,pages+1) %}<a href="?page={{ p }}&q={{ q }}" class="border px-3 py-1 rounded bg-white {% if p==page %}font-bold{% endif %}">{{ p }}</a>{% endfor %}</div>{% endif %}
{% endblock %}"""

for name, html in T3.items():
    with open(os.path.join(BASE, name), "w") as f:
        f.write(html)
print("part3 written:", len(T3))
