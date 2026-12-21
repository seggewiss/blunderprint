// The merge rule against the cases the Python stand-in is tested with too (tests/test_sync.py).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { type Change, merge, newest, type Stored } from "../src/merge.ts";

interface Case {
  name: string;
  device: string;
  before: Stored | null;
  change: Change;
  after: Stored;
  changed: boolean;
}

const { cases } = JSON.parse(readFileSync(new URL("./merge-cases.json", import.meta.url), "utf8")) as { cases: Case[] };

for (const c of cases) {
  test(c.name, () => {
    const { after, changed } = merge(c.before, c.change, c.device);
    assert.deepEqual(after, c.after);
    assert.equal(changed, c.changed);
  });
}

test("merging leaves the stored row alone", () => {
  const before: Stored = { d: { value: "x" }, s: { value: [1, "aa"] } };
  merge(before, { d: { value: "y" }, s: { value: 2 } }, "bb");
  assert.deepEqual(before, { d: { value: "x" }, s: { value: [1, "aa"] } });
});

test("the newest stamp of a change", () => {
  assert.equal(newest({ d: { a: 1, b: 2 }, s: { a: 5, b: 9 } }), 9);
  assert.equal(newest({ d: { a: 1 } }), 0);
});
