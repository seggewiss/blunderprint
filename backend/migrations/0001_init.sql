-- Blunderprint's sync backend (docs/sync.md)

-- Every synced row, merged: per column the value with the highest (stamp, device)
CREATE TABLE rows (
    t TEXT NOT NULL,      -- the table on the devices, or 'inbox' for fetched games
    k TEXT NOT NULL,      -- the row's key, the same on every device
    d TEXT NOT NULL,      -- {"column": value}; "_deleted": 1 marks a deleted row
    s TEXT NOT NULL,      -- {"column": [stamp, device]}
    q INTEGER NOT NULL,   -- when it last changed: a pull returns the rows changed after a device's cursor
    PRIMARY KEY (t, k)
);
CREATE UNIQUE INDEX rows_q ON rows(q);

-- The devices that may sync; a device is known by the SHA-256 of its token
CREATE TABLE devices (
    id       TEXT PRIMARY KEY,
    name     TEXT NOT NULL,
    platform TEXT NOT NULL,
    token    TEXT NOT NULL UNIQUE,
    created  INTEGER NOT NULL,
    seen     INTEGER NOT NULL
);

-- One-time setup codes (their SHA-256), each good for a day
CREATE TABLE codes (
    hash    TEXT PRIMARY KEY,
    expires INTEGER NOT NULL
);

-- The hybrid clock, rows written per day, the last game fetch and its cursors
CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
