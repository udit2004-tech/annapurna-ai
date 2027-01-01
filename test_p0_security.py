"""P0 security regression tests (AN-01..AN-08), 2027-01-01.
Run: .venv/bin/python test_p0_security.py  (fresh seeded local DB)
"""
import os, re, sqlite3, subprocess, sys
os.chdir(os.path.dirname(__file__))
os.environ.setdefault("ANNAPURNA_SEED_DEMO", "1")
os.environ.setdefault("ANNAPURNA_DEMO_PASSWORD", "LocalTest123!")
DEMO_PW = os.environ["ANNAPURNA_DEMO_PASSWORD"]
import seed  # noqa: F401
import app as appmod
from database import DB_PATH

client = appmod.app.test_client()
passed, failed = [], []
def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f" — {extra}" if extra and not cond else ""))
def token(c=client):
    return re.search(rb'name="csrf-token" content="([^"]+)"', c.get("/login").data).group(1).decode()
def post(path, data=None, c=client, **kw):
    return c.post(path, data={**(data or {}), "csrf_token": token(c)}, **kw)
def login(email, c=client):
    c.get("/logout")
    return post("/login", {"email": email, "password": DEMO_PW}, c=c, follow_redirects=True)
def db():
    c = sqlite3.connect(DB_PATH); c.row_factory = sqlite3.Row; return c
def uid(email):
    return db().execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()["id"]

# AN-01 seed gating + no published passwords
env = {k: v for k, v in os.environ.items() if k != "ANNAPURNA_SEED_DEMO"}
r = subprocess.run([sys.executable, "-c", "import seed"], capture_output=True, text=True, env=env)
check("AN-01 seed refuses without local opt-in", r.returncode != 0 and "Refusing to seed" in (r.stdout + r.stderr))
env2 = dict(os.environ, ANNAPURNA_SEED_DEMO="1", VERCEL="1")
r = subprocess.run([sys.executable, "-c", "import seed"], capture_output=True, text=True, env=env2)
check("AN-01 seed refuses on public host even with opt-in", r.returncode != 0 and "production/public" in (r.stdout + r.stderr))
docs = ""
for f in ("README.md", "COMPLETION_REPORT.md", "templates/login.html", "seed.py"):
    docs += open(f).read()
check("AN-01 no published demo passwords in docs/login/seed",
      not re.search(r"(Admin|Kitchen|Ngo|Volunteer|Sponsor|Restaurant|Hotel|Beneficiary|Donor)123", docs))
check("AN-01 public-demo banner + no auto-seed in app",
      "Public demo" in open("templates/base.html").read() and "runpy" not in open("app.py").read())

# AN-02 secret fail-closed
for label, extra in [("missing", {}), ("known-default", {"SECRET_KEY": "dev-only-change-me-annapurna"}), ("short", {"SECRET_KEY": "abc"})]:
    e = {k: v for k, v in os.environ.items() if k != "SECRET_KEY"}
    e.update(extra, VERCEL="1")
    r = subprocess.run([sys.executable, "-c", "import config"], capture_output=True, text=True, env=e)
    check(f"AN-02 production fails closed with {label} SECRET_KEY", r.returncode != 0)
e = dict(os.environ, VERCEL="1", SECRET_KEY="x" * 48)
r = subprocess.run([sys.executable, "-c", "import config; print(len(config.SECRET_KEY))"],
                   capture_output=True, text=True, env=e)
check("AN-02 strong production SECRET_KEY accepted", r.returncode == 0 and "48" in r.stdout)

# AN-04 CSRF
raw = appmod.app.test_client()
r = raw.post("/login", data={"email": "kitchen@annapurna.ai", "password": DEMO_PW})
check("AN-04 POST without CSRF token rejected 400", r.status_code == 400)
r = raw.post("/login", data={"email": "kitchen@annapurna.ai", "password": DEMO_PW, "csrf_token": token(raw)},
             follow_redirects=True)
check("AN-04 POST with form CSRF token works", r.status_code == 200 and b"Dashboard" in r.data)
r = raw.post("/pro/chatbot", data={"message": "hi"}, headers={"X-CSRF-Token": token(raw)})
check("AN-04 AJAX header CSRF token works", r.status_code in (200, 302))
r = raw.post("/pro/chatbot", data={"message": "hi"}, headers={"X-CSRF-Token": "wrong"})
check("AN-04 wrong CSRF token rejected", r.status_code == 400)

# AN-03 export scoping
c = db()
other_inst = c.execute("INSERT INTO institutions (name,type,email,city) VALUES ('Other Org','institution','o@x.in','Pune')").lastrowid
c.execute("""INSERT INTO donations (institution_id,created_by,food_name,category,food_type,quantity,unit,
             prep_date,storage_method,packaging,pickup_location,pickup_end,contact_person,status)
             VALUES (?,?, 'SecretOtherFood','rice','veg',10,'kg',date('now'),'Hot','Box','Elsewhere',
                     datetime('now','+4 hours'),'Other','eligible')""",
          (other_inst, uid("kitchen@annapurna.ai")))
c.commit(); c.close()
login("beneficiary@annapurna.ai")
check("AN-03 beneficiary cannot export NGO emails", client.get("/pro/reports/export/ngo.csv").status_code == 403)
check("AN-03 beneficiary cannot export donations", client.get("/pro/reports/export/donations.csv").status_code == 403)
login("ngo@annapurna.ai")
check("AN-03 NGO cannot export volunteer emails", client.get("/pro/reports/export/volunteer.csv").status_code == 403)
r = client.get("/pro/reports/export/donations.csv")
check("AN-03 NGO donation export excludes other org", r.status_code == 200 and b"SecretOtherFood" not in r.data)
login("kitchen@annapurna.ai")
r = client.get("/pro/reports/export/donations.csv")
check("AN-03 manager export scoped to own org", r.status_code == 200 and b"SecretOtherFood" not in r.data)
check("AN-03 manager cannot export NGO emails", client.get("/pro/reports/export/ngo.csv").status_code == 403)
login("admin@annapurna.ai")
r = client.get("/pro/reports/export/ngo.csv")
check("AN-03 super admin can export NGO report", r.status_code == 200 and b"ngo@annapurna.ai" in r.data)

# AN-05 QR revoke ownership
login("kitchen@annapurna.ai")
post("/pro/qr/new", {"kind": "donation_pickup", "ref_id": "1"}, follow_redirects=True)
qid = db().execute("SELECT MAX(id) i FROM secure_qr_tokens").fetchone()["i"]
login("volunteer@annapurna.ai")
r = post(f"/pro/qr/{qid}/revoke")
check("AN-05 other user cannot revoke QR (404)", r.status_code == 404 and
      db().execute("SELECT revoked FROM secure_qr_tokens WHERE id=?", (qid,)).fetchone()["revoked"] == 0)
login("kitchen@annapurna.ai")
post(f"/pro/qr/{qid}/revoke", follow_redirects=True)
check("AN-05 owner can revoke QR",
      db().execute("SELECT revoked FROM secure_qr_tokens WHERE id=?", (qid,)).fetchone()["revoked"] == 1)

# AN-06 OTP lockout + counterparty binding
c = db()
did = c.execute("SELECT id FROM donations WHERE status='eligible' ORDER BY id LIMIT 1").fetchone()["id"]
aid = c.execute("INSERT INTO assignments (donation_id,volunteer_id,status) VALUES (?,?,'accepted')",
                (did, uid("volunteer@annapurna.ai"))).lastrowid
c.commit(); c.close()
login("kitchen@annapurna.ai")
r = post("/pro/otp/request", {"purpose": "pickup", "ref_id": str(aid)})
check("AN-06 non-assigned user cannot request pickup OTP", r.status_code == 403)
login("volunteer@annapurna.ai")
code = post("/pro/otp/request", {"purpose": "pickup", "ref_id": str(aid)}).get_json()["code"]
for _ in range(5):
    post("/pro/otp/verify", {"purpose": "pickup", "ref_id": str(aid), "code": "000000"})
r = post("/pro/otp/verify", {"purpose": "pickup", "ref_id": str(aid), "code": code})
check("AN-06 OTP locked after 5 failed attempts", r.status_code == 429)

# AN-07 GPS scope/consent/expiry, timeline, forecast scope
c = db()
vol = uid("volunteer@annapurna.ai")
c.execute("UPDATE users SET tracking_consent=1 WHERE id=?", (vol,))
c.execute("INSERT INTO volunteer_positions (volunteer_id,lat,lng,assignment_id) VALUES (?,?,?,?)",
          (vol, 18.52, 73.85, aid))
c.commit(); c.close()
login("hotel@annapurna.ai")  # manager of a different org
r = client.get("/pro/volunteer/live")
check("AN-07 other-org manager cannot see volunteer GPS", b"Asha Volunteer" not in r.data)
login("kitchen@annapurna.ai")  # donor org of the assignment
r = client.get("/pro/volunteer/live")
check("AN-07 assignment org manager can see consented GPS", b"Asha Volunteer" in r.data)
c = db(); c.execute("UPDATE users SET tracking_consent=0 WHERE id=?", (vol,)); c.commit(); c.close()
r = client.get("/pro/volunteer/live")
check("AN-07 consent withdrawn hides GPS at read", b"Asha Volunteer" not in r.data)
login("beneficiary@annapurna.ai")
check("AN-07 unrelated user cannot view delivery timeline",
      client.get(f"/pro/deliveries/{aid}").status_code == 404)
login("volunteer@annapurna.ai")
check("AN-07 assigned volunteer can view timeline", client.get(f"/pro/deliveries/{aid}").status_code == 200)
login("beneficiary@annapurna.ai")
r = client.get("/pro/forecast/evaluate")
check("AN-07 forecast evaluation scoped (no other-org actuals)", b">0<" in r.data or b"insufficient" in r.data.lower())

# AN-08 prep-time honesty
login("kitchen@annapurna.ai")
batch = db().execute("""SELECT b.id FROM inventory_batches b JOIN inventory_items i ON i.id=b.item_id
                        WHERE i.name='Mixed Vegetables'""").fetchone()["id"]
before = db().execute("SELECT COUNT(*) c FROM donations WHERE source_batch_id=?", (batch,)).fetchone()["c"]
r = post(f"/pro/rescue/inventory/{batch}/donate",
         {"quantity": "5", "food_type": "veg", "packaging": "Crates",
          "storage_method": "Cold storage", "pickup_location": "Pune"}, follow_redirects=True)
after = db().execute("SELECT COUNT(*) c FROM donations WHERE source_batch_id=?", (batch,)).fetchone()["c"]
check("AN-08 rescue without prep time refused, nothing created",
      before == after and b"actual preparation" in r.data)
r = post(f"/pro/rescue/inventory/{batch}/donate",
         {"quantity": "5", "food_type": "veg", "packaging": "Crates",
          "storage_method": "Cold storage", "pickup_location": "Pune",
          "prep_date": "2026-12-31", "prep_time": "06:30"}, follow_redirects=True)
row = db().execute("SELECT prep_date,prep_time FROM donations WHERE source_batch_id=? ORDER BY id DESC",
                   (batch,)).fetchone()
check("AN-08 manager-entered prep time stored exactly",
      row is not None and row["prep_date"] == "2026-12-31" and row["prep_time"] == "06:30")

print(f"\n{len(passed)} passed, {len(failed)} failed")
if failed:
    print("FAILED:", failed); sys.exit(1)
print("ALL P0 TESTS PASSED")
