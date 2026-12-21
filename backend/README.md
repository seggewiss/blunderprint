# Blunderprint's sync backend

A Cloudflare Worker that keeps your devices' libraries the same and fetches your new games every hour. It runs in
your own Cloudflare account on the free plan, with no card on file: a Worker, a D1 database and a KV namespace for
the daily copies. How it works is in [docs/sync.md](../docs/sync.md).

## Set it up (once)

You need Node.js 24 or newer and a free Cloudflare account.

```powershell
cd backend
npm ci
node setup.mjs
```

`setup.mjs` opens Cloudflare's sign-in in your browser the first time, asking only for Workers, D1 and KV. It creates
the database `blunderprint` and the namespace `blunderprint-copies` (or finds them, if they're there), deploys the
Worker and prints its address and a setup code. A new account has no workers.dev name yet: wrangler asks you for one,
and the backend's address becomes `https://blunderprint-sync.<name>.workers.dev`; the first minute or two after that,
the address doesn't answer yet. In Blunderprint, open Settings › Sync and devices, paste both and press Connect this PC.

A setup code works once, for 24 hours. For another device, or to connect this one again:

```powershell
node setup.mjs code
```

Your account's ids go in `wrangler.local.jsonc`, which git ignores. To update the Worker after a change, run
`node setup.mjs` again: it reuses what's there.

## Work on it

```powershell
npm test          # the merge rule and the game parsing (Node's own test runner)
npm run check     # TypeScript
```

To try the Worker against the app's sync, run it on this PC and point the Python test at it:

```powershell
node setup.mjs local
npx wrangler dev --port 8787
```

Then, in another terminal at the repository root, with the two codes `setup.mjs local` printed:

```powershell
$env:BLUNDERPRINT_TEST_BACKEND = 'http://127.0.0.1:8787'
$env:BLUNDERPRINT_TEST_CODES = 'CODE1,CODE2'
.venv\Scripts\python.exe -m pytest tests/test_sync_backend.py
```

`wrangler dev` keeps its database in `.wrangler/`, which git ignores; delete that folder to start empty.
