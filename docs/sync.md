# Sync

How a device keeps its library the same as the others through the player's own backend. The core side is
`src/blunderprint/sync.py` (no Qt, as the phone runs it too); the backend is the Cloudflare Worker in `backend/`.

## The pieces

- **This device** works on its own SQLite database as always. While it's connected, triggers write every change to
  a local change log (`sync_outbox`). A sync round pushes the log, pulls what the backend has that this device
  hasn't seen, and applies it. Offline, nothing waits: the log grows and goes out later.
- **The backend** is a Worker with a D1 database (`rows`: the merged state of every synced row) and a KV namespace
  (the daily copies). It merges without chess logic: per column, the newest change wins. Every hour it fetches new
  games from Chess.com and Lichess into an inbox the devices import from. It lives in the player's own Cloudflare
  account, on the free plan; `backend/README.md` sets it up.

## Ids that are the same on every device

| Table | Key on the wire |
| --- | --- |
| games | `hash` (the game's URL, or a hash of its moves for a pasted PGN) |
| moves, drill, drill_human | `<game hash>/<ply>` |
| drill_reviews | `uid` (it had one already) |
| puzzles, puzzle_drill | the Lichess puzzle id |
| settings | the key, for the settings that describe the player (`sync.SYNCED_SETTINGS`); never tokens, keys, paths or the board |
| training_log, plan_tasks, resources, coach_reviews, coach_chats, puzzle_attempts, endgame_attempts | new `uid` column, random |
| books, book_pages, book_exercises | `uid` column, random; pages and exercises point at their book or page by uid text |
| own_attempts | `uid` column, random; points at its game by the game's hash |
| milestones | new `uid` column, `<phase>:<title>`, so every device names the built-in milestones alike |

Local row ids never leave the device. A column that points at another row by its local id (`moves.game_id`,
`training_log.plan_task`) travels as that row's key and is turned back into a local id on arrival.

## The change log

`sync.install` creates three triggers per table. An insert logs `*` (every column), an update logs the columns whose
value changed, a delete logs `-`, each with the row's wire key and a stamp. The stamp is a hybrid clock:
milliseconds since 1970, but never less than one more than the newest stamp this device has seen, so a change made
after seeing another device's change always counts as newer, even when the clocks differ. The triggers exist only
while the device is connected; `sync.uninstall` drops them with the log.

## Merging

A row on the wire is `{"t": table, "k": key, "d": {column: value}, "s": {column: stamp}}`. A delete is the column
`_deleted` set to 1; a row inserted again sets it back to 0. The backend keeps, per column, the value with the
highest `(stamp, device id)`. That is a join, so every device ends with the same row whatever order changes arrive
in.

What this means for each kind of data:

- **Games** are one row per hash: a game fetched by the backend and imported on a device is one game.
- **Analysis** (moves, a game's summary, drill cards): the latest analysis wins. A device doesn't analyse a game
  another device has analysed already. The phone analyses only games at least an hour old that no device has analysed,
  while it charges, and checks again right before saving (after a sync round), so a PC that's on gets them first.
- **Answers** (drill_reviews, puzzle and endgame attempts, the training log) are events with their own ids, so
  every answer is kept. When an answer arrives that is older than one this device has for the same card, the card's
  schedule is worked out again from all its answers in time order (`srs.replay`) and the result is synced as a
  normal change.
- **Plan, notes, settings**: the latest change wins per column, so moving a task to Friday on one device and
  renaming it on another both apply.
- **A delete** wins over changes made at the same time elsewhere, unless the row is inserted again later.

## A round

1. Push the log in chunks (`sync.CHUNK` rows a request), then drop the pushed entries.
2. Pull every row the backend changed after this device's cursor, page by page.
3. In one transaction: apply the rows in parent-first table order, skipping columns that changed here since step 1
   (they go out in the next round), then delete the log entries the apply itself made.
4. Import the inbox's new games with `pgnio`, as Sync games does, except games deleted on purpose.

The first round after connecting pushes every row with stamp 0, so wherever the backend already has a value, the
backend's value stays. A device that joins a backend with a library already on it takes that library's plan and
milestones instead of adding its own defaults.

## On the desktop

`ui/sync_link.py` runs one job at a time on its own thread and database connection: a round when the app starts,
every 5 minutes, and within half a minute of a change made here (it checks the log every 30 seconds). After a round
that failed, it waits for the 5-minute one, or *Try now*. The first round of the day also sends the day's copy;
a copy that doesn't go out is tried again an hour later. The backend's `status` is asked for only while Settings
shows the card, at most once a minute: it lists the copies, and KV allows 1,000 lists a day.

*Sync games* asks the backend to fetch, then runs a round. When that fails for any reason, it fetches from
Chess.com and Lichess directly, as without sync; the games are the same games either way. When the backend
answers but one site turned it away (the fetch's `error` names it, as in `Lichess: …`), this PC fetches that site
directly and the next round takes its games to the backend. A backend that answers `auth` doesn't know this device
any more: sync stops here without asking it again.

Lichess runs at most two game downloads at a time per IP address, and a Worker shares its address with other
people's Workers, so Lichess sometimes answers the backend 429 when nothing is wrong on our side. The hourly job
then waits the minute Lichess asks for and tries once more; Sync games doesn't wait, since this PC can fetch
directly.

*Add a device…* asks the backend for a setup code and shows it as a QR code holding
`blunderprint://join?address=<the backend's address>&code=<the code>` (`sync.join_link`), and as text to type. While
the window is open it asks for the device list every 5 seconds, for at most 10 minutes, to say when the new device
has connected. *Remove…* beside another device makes its token stop working at once.

## On the phone

The phone app (`android/`) runs the same core through Chaquopy: `mobile.py` is what its screens call, one function
per question, each answering JSON. It joins by scanning the desktop's QR code with Google's code scanner (the app
itself never gets the camera), or with the address and code typed in. The token is kept encrypted with a key in
Android's keystore (`secret.use_store`). A round runs when the app opens, every 15 minutes while there's a network
(WorkManager decides the exact moment when the app is closed), and about 30 seconds after a change made on the phone.

## Restoring a backup while syncing

Restored the plain way, a backup would be undone by the next round, which brings the backend's newer rows back.
So *Restore a backup* keeps this device's sync settings (`sync.keep_for_restore`), restores, and then
(`sync.after_restore`) logs every row of the backup as changed now and pulls everything again from the start. The
backup's values win on every device; rows added after the backup stay, because the pull brings them back. A backup
from before the device synced has no row ids: its rows get the ids they have now, by local row id, so they aren't
sent a second time under new ones.

## The backend's API

All requests but `hello` and `register` carry `Authorization: Bearer <device token>`.

| Request | Does |
| --- | --- |
| `GET /v1/hello` | `{"app": "blunderprint", "version": 1}`: tells a Blunderprint backend from anything else |
| `POST /v1/register` | `{code, name, platform}` → `{device, token}`; a setup code works once, for a day |
| `POST /v1/codes` | `{code, expires}`: a setup code for another device, made by a connected one; at most 5 unused at a time |
| `GET /v1/status` | devices, rows, rows written today, the last game fetch, the copies |
| `GET /v1/devices` | `{devices}` alone, without listing the copies: what Add a device… asks every 5 seconds |
| `POST /v1/push` | `{rows: [...]}`, at most `MAX_PUSH` rows |
| `GET /v1/pull?after=<seq>&limit=<n>[&count=1]` | `{rows, last, more, hlc}`: rows changed after `seq`, oldest first, at most 1,000; with `count=1` also `total`, how many changed after `seq` (the phone's download shows it) |
| `POST /v1/fetch` | fetch new games now (what Sync games asks for); pressed twice within 20 s, the first fetch's result |
| `GET/PUT /v1/copies/<YYYY-MM-DD>.db.gz`, `GET /v1/copies` | the daily copies, gzipped, up to 25 MB; the newest 14 are kept |
| `DELETE /v1/devices/self`, `DELETE /v1/devices/<id>` | stop syncing: that device's token stops working |

Errors are `{"error": kind, "message": ...}` with kind `auth`, `code`, `limit` (Cloudflare's free daily limit is
used up), `bad` or `error`.

## Games the backend fetches

Every hour the Worker reads `chesscom_user`, `lichess_user`, `use_chesscom`, `use_lichess` and `sync_months` from the
synced settings and fetches new games the way `pgnio` does: Chess.com's monthly archives, and Lichess's game export
with the same parameters. Each game becomes a row of the table `inbox`, keyed by its normalised URL, holding the
PGN untouched. Devices import those rows; the hash is the same URL, so games fetched both ways are one game. A source
that fails keeps its cursor and is tried again the next hour; the error shows in `status`. Inbox rows older than 60
days are pruned once a day: every device has imported them by then or will fetch the game itself.

## Free limits

Workers Free allows 100,000 requests a day and 10 ms of CPU and 50 database calls per request; D1 Free 100,000 rows
written and 5 million read a day, 500 MB per database. A round is 2 to 4 requests; a push of `MAX_PUSH` rows is one
batch. Over the daily limit, D1 refuses writes until midnight UTC and the device keeps its changes until then.

The 10 ms of CPU are the tight one for the game fetch: it parses a month of Chess.com games at a time. A month of a
hundred games is well inside it; a player with many hundreds a month (tried: 247 games over two months, in
`wrangler dev`, which doesn't enforce the limit) is near it. Over it, Cloudflare stops the fetch before it adds
anything, every hour, and `status` keeps showing the last fetch that finished.

The copies are in Workers KV rather than R2: R2 asks for a payment method on file even on its free tier, KV doesn't.
KV Free allows 1 GB and 1,000 writes a day, 25 MB a value: a copy a day of a library that gzips to under 25 MB.
