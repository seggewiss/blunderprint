// Reading fetched games: the same games, and the same ids, as pgnio.py takes from the same answers.
import assert from "node:assert/strict";
import { test } from "node:test";

import { archivesFrom, chesscomGames, header, lichessGames, normalizeUrl, splitPgn } from "../src/games.ts";

const LICHESS = `[Event "Rated blitz game"]
[Site "https://lichess.org/AbCdEf12"]
[White "me"]
[Black "opp"]
[Result "1-0"]
[Variant "Standard"]

1. e4 e5 2. Nf3 1-0


[Event "Rated blitz game"]
[Site "https://lichess.org/Zz9Yy8Xx"]
[White "opp"]
[Black "me"]
[Result "0-1"]
[Variant "Chess960"]

1. e4 e5 0-1

[Event "Casual rapid game"]\r
[Site "https://lichess.org/Qq1Ww2Ee/"]\r
[White "me"]\r
[Black "friend"]\r
[Result "1/2-1/2"]\r
\r
1. d4 d5 1/2-1/2
`;

test("a Lichess export splits into its games, standard chess only", () => {
  assert.equal(splitPgn(LICHESS).length, 3);
  const games = lichessGames(LICHESS, "me");
  assert.deepEqual(games.map((g) => g.key), ["https://lichess.org/AbCdEf12", "https://lichess.org/Qq1Ww2Ee"]);
  assert.equal(games[0].source, "lichess");
  assert.equal(header(games[0].pgn, "Black"), "opp");
  assert.ok(games[0].pgn.endsWith("1-0\n"));
});

test("URLs lose their query and trailing slash, as in pgnio.record", () => {
  assert.equal(normalizeUrl("https://www.chess.com/game/live/123?ref=x"), "https://www.chess.com/game/live/123");
  assert.equal(normalizeUrl("https://lichess.org/AbCdEf12/"), "https://lichess.org/AbCdEf12");
});

test("Chess.com archives from the month of the cursor on", () => {
  const base = "https://api.chess.com/pub/player/me/games";
  const all = [`${base}/2026/09`, `${base}/2026/10`, `${base}/2026/11`, `${base}/2026/12`];
  assert.deepEqual(archivesFrom(all, Date.UTC(2026, 10, 30, 23)), [`${base}/2026/11`, `${base}/2026/12`]);
  assert.deepEqual(archivesFrom(all, Date.UTC(2027, 0, 1)), []);
});

test("Chess.com games: chess only, ended after the cursor", () => {
  const since = Date.UTC(2026, 11, 20);
  const archive = {
    games: [
      { url: "https://www.chess.com/game/live/1", pgn: "[Event \"Live\"]\n\n1. e4 *", rules: "chess", time_class: "blitz",
        end_time: since / 1000 + 60 },
      { url: "https://www.chess.com/game/live/2", pgn: "[Event \"Live\"]\n\n1. e4 *", rules: "chess960",
        end_time: since / 1000 + 60 },
      { url: "https://www.chess.com/game/live/3", pgn: "[Event \"Live\"]\n\n1. e4 *", rules: "chess",
        end_time: since / 1000 - 60 },
      { url: "https://www.chess.com/game/daily/4", rules: "chess", end_time: since / 1000 + 60 },
    ],
  };
  const games = chesscomGames(archive, "me", since);
  assert.deepEqual(games.map((g) => [g.key, g.time_class]), [["https://www.chess.com/game/live/1", "blitz"]]);
});
