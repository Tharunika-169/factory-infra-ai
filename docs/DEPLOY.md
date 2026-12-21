# Putting the website on the internet

What is ready in the project (nothing is published by itself):

| Piece | Where |
|---|---|
| Sign-in page, session cookie (HttpOnly, SameSite=Strict, Secure), CSRF check on every decision | `scripts/serve_reports.py --public` |
| Wrong-key lockout (5 tries, then 5 minutes), audit log of sign-ins and refusals | `agents/auth.py`, `/activity` |
| Security headers (no framing, no sniffing, no caching, CSP, HSTS) | every page |
| Container recipe | `Dockerfile`, `.dockerignore` |
| Hosting recipe for Render | `render.yaml` |

## You must do these (I cannot do them for you)

1. Put the project on GitHub (private repo is fine). `.env` and `data/` are already git-ignored.
2. Create an account at a host that runs Docker, e.g. Render (render.com). Connect the repo; it reads `render.yaml`.
3. In the host's dashboard set the **secret** `FACTORY_USERS`:
   `asha:approver:LONG-RANDOM-KEY-1,vera:viewer:LONG-RANDOM-KEY-2`
   Keys must be 16+ characters. Make them with `python -c "import secrets; print(secrets.token_urlsafe(24))"`.
   Never put them in the repo or in a chat.
4. Open the address the host gives you (https://...). Sign in with a key.

## What the public site shows

- `DEMO_SEED=1`: an empty site is filled with **simulated** runs and every page says "SIMULATED DATA". Nothing real is connected.
- `DEMO_FEED_MIN=10`: one more simulated run every 10 minutes (labelled simulated), so the dashboard keeps moving.
- For real data the monitor (`python -m scripts.monitor`) must run next to the site and write to the same disk (`DATA_DIR`). On Render that is a second service (background worker) sharing the disk, or one container running both. Not set up yet.

## Honest limits

- The blueprint uses Render's FREE plan: no persistent disk, so reports reset on each restart (the demo refills itself), and the site sleeps after about 15 minutes without visitors; the next visit takes about a minute. Fine for a demo, not for real decisions. For real use, switch `plan` to a paid one and add a `disk:` block mounted at `/data`.
- Sessions live in memory: a restart signs everyone out (they just sign in again).
- The Docker build has not been run on this computer (Docker is not installed here). The server itself is tested with 19 tests (`tests/test_public_site.py`).
- Sign-in is one key per person. Add your host's own protections (rate limits, a firewall) before putting real plant data online.

## Try the public mode on your own computer first

```
FACTORY_USERS="asha:approver:abcdefghijklmnop1234,vera:viewer:qrstuvwxyz5678abcd" \
DATA_DIR=/tmp/factory-site INSECURE_COOKIE=1 DEMO_SEED=1 PORT=9000 \
python -m scripts.serve_reports --public
```
Open http://127.0.0.1:9000 and sign in. (`INSECURE_COOKIE=1` is only for http on your own computer.)
