# AI usage — Warehouse API

## Tools

- **Claude Code** — for the implementation and the tests: writing the Django code,
  running migrations and the server, and running `manage.py test`.
- **Claude chat** — for planning the spec, reviewing progress between phases, and
  working through the deployment steps (Render, Neon, Vercel).

## How I worked

I wrote a spec (`CLAUDE.md`) for this repo up front, then built it in the six phases
listed there, one at a time. After each phase I ran it myself and checked the behaviour
against the spec — fresh `migrate`, `seed_demo` run twice for idempotency, and the
endpoints and error paths by hand — and only committed once a phase actually worked.
Each phase is its own commit.

## What verification caught

- **Login returned 403 instead of 401.** DRF downgrades `AuthenticationFailed` to 403
  when the view has no authenticators, so bad credentials gave the wrong status. Caught
  by checking the response, fixed with a dedicated 401 exception class.
- **Stale server processes caused false 500s.** While testing the UI against the API,
  old `runserver` processes were still bound to the port pointing at a deleted database,
  which produced 500s that looked like app bugs. The app was fine; I started killing
  leftovers properly between runs.
- **Vercel rejected Node 20.** The UI wouldn't deploy on Node 20 (discontinued), so I
  moved the frontend to Node 24 LTS and re-ran its build and the full end-to-end suite
  to confirm nothing broke.
- **A whitespace issue created an extra user.** After the first Render deploy the hosted
  database had a 4th account, `" demo_admin"` with a leading space, because an `EVAL_*`
  value had a stray space and the seed created a distinct user. I deleted the extra user,
  reset the real demo passwords, and hardened `seed_demo` to strip the env values so it
  can't recur.
- **Neon CLI files were committed by mistake.** Setting up Neon added `neon.ts`,
  `package.json` and `package-lock.json` to this Python repo. I removed them with
  `git rm` (keeping only the real fix — disabling psycopg prepared statements for the
  pooled connection) and then scanned the full git history for any connection string or
  password; it came back clean (the real `DATABASE_URL` only ever lived in a gitignored
  `.env.local`).

## Uncertainty

- **No Linux fresh-clone run.** Everything was developed and verified on Windows; a clean
  clone → install → migrate → seed → test on Linux (Codespaces/CI) hasn't been done yet.
- **Free-tier cold starts.** The Render service sleeps when idle, so the first request
  after a quiet period can take roughly 50 seconds before responses are fast again.
