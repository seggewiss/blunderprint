// Sets up Blunderprint's sync backend in your own Cloudflare account (docs/sync.md), once.
//
//   node setup.mjs              sign in if needed, create the database and the copies' namespace, deploy the Worker,
//                               then print its address and a setup code
//   node setup.mjs code         a new setup code: to connect a device again, or another device
//   node setup.mjs local        for `wrangler dev` on this PC: the tables, and two setup codes
//
// A setup code works once, for 24 hours. Only its SHA-256 is stored.
import { spawn } from "node:child_process";
import { createHash, randomInt } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const WRANGLER = fileURLToPath(new URL("./node_modules/wrangler/bin/wrangler.js", import.meta.url));
const TEMPLATE = "wrangler.jsonc";
const LOCAL = "wrangler.local.jsonc"; // your account's ids: not in git
const DATABASE = "blunderprint";
const NAMESPACE = "blunderprint-copies";
const ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; // no 0/O or 1/I to mix up
const DAY = 86_400_000;
// What the sign-in asks for: Workers, D1 and KV only, not wrangler's default of nearly everything (billing included)
const SCOPES = ["account:read", "user:read", "workers:write", "workers_scripts:write", "workers_kv:write", "d1:write"];

function environment(unattended) {
  const env = { ...process.env, WRANGLER_SEND_METRICS: process.env.WRANGLER_SEND_METRICS ?? "false" };
  if (unattended) env.CI = "true"; // no "Ok to proceed?" questions
  return env;
}

/** Run wrangler; its output is shown unless quiet, and returned: `out` all of it, `stdout` the answer alone. */
function wrangler(args, { quiet = false, unattended = false } = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [WRANGLER, ...args], {
      stdio: ["inherit", "pipe", "pipe"],
      env: environment(unattended),
    });
    let out = "";
    let stdout = "";
    for (const [stream, echo] of [[child.stdout, process.stdout], [child.stderr, process.stderr]]) {
      stream.on("data", (chunk) => {
        out += chunk;
        if (stream === child.stdout) stdout += chunk;
        if (!quiet) echo.write(chunk);
      });
    }
    child.on("error", reject);
    child.on("close", (code) => resolve({ code, out, stdout }));
  });
}

/** Run wrangler in this terminal, so it can ask its questions. */
function wranglerAsking(args) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [WRANGLER, ...args], { stdio: "inherit", env: environment(false) });
    child.on("error", reject);
    child.on("close", resolve);
  });
}

async function must(args, options) {
  const { code, out, stdout } = await wrangler(args, options);
  if (code !== 0) {
    if (options?.quiet) process.stderr.write(out);
    throw new Error(`wrangler ${args.join(" ")} failed (exit code ${code})`);
  }
  return stdout;
}

function jsonIn(text) {
  const start = text.search(/^\s*[[{]/m);
  if (start < 0) throw new Error(`wrangler didn't answer with JSON:\n${text}`);
  return JSON.parse(text.slice(start));
}

async function signIn() {
  const { code, out } = await wrangler(["whoami"], { quiet: true });
  if (code !== 0 || /not authenticated|not logged in/i.test(out)) {
    console.log("Sign in to Cloudflare in the browser window that opens, then come back here.");
    await must(["login", "--scopes", ...SCOPES]);
  }
}

async function database() {
  const find = async () => jsonIn(await must(["d1", "list", "--json"], { quiet: true })).find((d) => d.name === DATABASE);
  let found = await find();
  if (!found) {
    await must(["d1", "create", DATABASE, "--update-config=false"], { unattended: true });
    found = await find();
  }
  return found.uuid;
}

async function namespace() {
  const find = async () => jsonIn(await must(["kv", "namespace", "list"], { quiet: true }))
    .find((n) => n.title === NAMESPACE || n.title.endsWith(`-${NAMESPACE}`));
  let found = await find();
  if (!found) {
    await must(["kv", "namespace", "create", NAMESPACE, "--update-config=false"], { unattended: true });
    found = await find();
  }
  return found.id;
}

function writeLocalConfig(databaseId, namespaceId) {
  const text = readFileSync(TEMPLATE, "utf8")
    .replace("00000000-0000-0000-0000-000000000000", databaseId)
    .replace("00000000000000000000000000000000", namespaceId);
  writeFileSync(LOCAL, `// Written by setup.mjs for your Cloudflare account. Not in git.\n${text}`);
}

async function newCode(where) {
  const code = Array.from({ length: 8 }, () => ALPHABET[randomInt(ALPHABET.length)]).join("");
  const hash = createHash("sha256").update(code).digest("hex");
  const sql = `INSERT INTO codes(hash, expires) VALUES ('${hash}', ${Date.now() + DAY})`;
  const target = where === "local" ? ["--local", "--config", TEMPLATE] : ["--remote", "--config", LOCAL];
  await must(["d1", "execute", DATABASE, ...target, "--command", sql], { quiet: true, unattended: true });
  return code;
}

const shown = (code) => `${code.slice(0, 4)}-${code.slice(4)}`;

/** Deploy, and return the Worker's address. A new account has no workers.dev address yet: wrangler asks for one. */
async function deploy() {
  const args = ["deploy", "--config", LOCAL];
  let { code, out } = await wrangler(args);
  if (code !== 0 && /workers\.dev subdomain/i.test(out)) {
    console.log(`
Your Cloudflare account needs a workers.dev name first. Your backend's address will be
https://blunderprint-sync.<name>.workers.dev, and anyone can see the name. Answer wrangler's questions below.
`);
    if (await wranglerAsking(args) !== 0) throw new Error("The deploy didn't finish.");
    ({ code, out } = await wrangler(args, { quiet: true })); // again, to read the address
  }
  if (code !== 0) throw new Error(`wrangler deploy failed (exit code ${code})`);
  return /https:\/\/[a-z0-9.-]+\.workers\.dev/i.exec(out)?.[0] ?? "(see the deploy output above)";
}

async function main() {
  const what = process.argv[2] ?? "";
  if (what === "code") {
    console.log(`Setup code: ${shown(await newCode("remote"))} (works once, for 24 hours)`);
    return;
  }
  if (what === "local") {
    await must(["d1", "migrations", "apply", DATABASE, "--local", "--config", TEMPLATE], { quiet: true, unattended: true });
    console.log(`Setup codes for wrangler dev: ${await newCode("local")},${await newCode("local")}`);
    return;
  }
  if (what) throw new Error(`Unknown command "${what}". Run node setup.mjs, node setup.mjs code or node setup.mjs local.`);

  await signIn();
  console.log("Creating the database and the copies' storage (or finding them, if they're there already)...");
  writeLocalConfig(await database(), await namespace());
  await must(["d1", "migrations", "apply", DATABASE, "--remote", "--config", LOCAL], { quiet: true, unattended: true });
  console.log("Deploying the Worker...");
  const address = await deploy();
  const code = await newCode("remote");
  console.log(`
Your backend is ready.
  Address:     ${address}
  Setup code:  ${shown(code)}  (works once, for 24 hours)
In Blunderprint, open Settings > Sync and devices, paste both and press Connect this PC.`);
}

main().catch((e) => {
  console.error(e instanceof Error ? e.message : e);
  process.exit(1);
});
