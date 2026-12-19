"use strict";
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const M = require("../src/engine");
const books = require("../instruments.json");
const yen = books["USD/JPY"],
  stock = books.AAPL,
  c = M.defaults(yen);
const close = (x, y, tol = 1e-7) => assert.ok(Math.abs(x - y) < tol, x + " vs " + y);
const tape = M.sample(yen, "Normal session");
const book = (n = 8) =>
  Array.from({ length: n }, (_, i) => ({
    ms: 1700000000000 + 100 * i,
    seq: i + 1,
    bid: 100,
    ask: 100.02,
    bs: 100,
    as: 100,
    side: "-",
    price: 0,
    size: 0,
  }));
const passive = { ...M.defaults(stock), half: 1, queue: 1, bps: 0, unitFee: 0 };
test("V47 simulated tape preserves both existing benchmarks", () => {
  const rows = M.csvRows(fs.readFileSync(__dirname + "/v47_usdjpy.csv", "utf8"), "USD/JPY", yen);
  for (const [policy, net, dd, fills] of [
    ["Fixed", 6.213341121949545, 4.8658764396697505, 371],
    ["Inventory", 3.4400696366169834, 1.3623675312338217, 171],
    ["Flow-aware", 3.9124331243923294, 1.6664138500312502, 127],
  ]) {
    const s = M.run(rows, yen, c, policy).summary;
    close(s.net, net);
    close(s.worst, dd);
    assert.equal(s.passive, fills);
  }
});
for (const [symbol, b] of Object.entries(books))
  test(symbol + " price, accounting and limit invariants", () => {
    const cfg = { ...M.defaults(b), inventory: 3, size: 2, latency: 3 };
    for (const scene of M.scenarios) {
      const raw = M.sample(b, scene, 331, 380);
      assert.deepEqual(M.csvRows(M.exportTape(raw, symbol), symbol, b), raw);
      for (const p of M.policies) {
        const { history: h, fills, summary: s } = M.run(raw, b, cfg, p);
        let qty = 0,
          cost = 0,
          edge = 0;
        for (const f of fills) {
          if (f.type === "Maker") {
            assert.ok(f.i >= f.decision + cfg.latency);
            assert.equal(h[f.decision][f.sign === 1 ? "bid" : "ask"], f.price);
            assert.ok(f.size <= raw[f.i].size);
            assert.equal(raw[f.i].side, f.sign === 1 ? "S" : "B");
          }
          qty += f.sign * f.size;
          cost += f.fee;
          edge += f.edge;
          assert.equal(f.qty, qty);
          assert.ok(Math.abs(qty) <= b.unit * cfg.inventory);
        }
        for (const a of h) {
          if (a.bid !== null) {
            assert.ok(a.bid > 0 && a.bid < raw[a.i].ask);
            close(a.bid / b.tick, Math.round(a.bid / b.tick));
          }
          if (a.ask !== null) {
            assert.ok(a.ask > raw[a.i].bid);
            close(a.ask / b.tick, Math.round(a.ask / b.tick));
          }
          if (a.bid && a.ask) assert.ok(a.bid < a.ask);
          close(a.pnl, a.edge + a.move + a.sweep - a.fees);
          assert.ok(a.gross <= s.maxGross + 1e-6);
        }
        assert.equal(qty, s.qty);
        close(cost, s.fees);
        close(edge, s.edge + s.sweep);
        close(s.worst, Math.max(...h.map((r) => r.dd)));
      }
    }
  });
test("invalid, unordered, crossed and off-grid records fail closed", () => {
  const rows = book();
  for (const update of [
    { bid: 100.023 },
    { ask: 100 },
    { side: "T" },
    { seq: 1 },
    { ms: 1 },
    { size: -1 },
    { bs: 0 },
    { ask: Infinity },
    { side: "B", price: 100, size: 0 },
  ]) {
    const text = M.exportTape(
      rows.map((r, i) => (i === 1 ? { ...r, ...update } : r)),
      "AAPL",
    );
    assert.throws(() => M.csvRows(text, "AAPL", stock));
  }
  const text = M.exportTape(rows, "AAPL");
  for (const s of [
    text.replace("Z", ""),
    text.replace(/^\d{4}-\d\d-\d\d/m, "2026-02-31"),
    text.replace("AAPL", "MSFT"),
    text.replace("100.02", "NaN"),
    text.replace("time,", ""),
  ])
    assert.throws(() => M.csvRows(s, "AAPL", stock));
});
test("queue ahead is consumed first and trade size constrains fills", () => {
  const r = book(5);
  for (let i = 1; i <= 2; i++) Object.assign(r[i], { side: "S", price: 100, size: 60 });
  const run = M.run(r, stock, passive, "Fixed");
  assert.deepEqual(
    run.history.map((s) => s.qty),
    [0, 0, 20, 20, 0],
  );
  assert.deepEqual(
    run.fills.map((f) => f.type),
    ["Maker", "Close"],
  );
  close(run.summary.net, 0);
  assert.equal(run.fills[0].m5, null);
  close(run.fills[0].m1, 0.2);
  const high = M.run(r, stock, { ...passive, unitFee: 0.005 }, "Fixed");
  close(high.summary.net, -0.2);
  assert.equal(M.run(r, stock, { ...passive, latency: 3 }, "Fixed").fills.length, 0);
});
test("price-only rows cannot create fills", () => {
  const result = M.run(book(), stock, passive, "Fixed");
  assert.equal(result.summary.net, 0);
  assert.equal(result.fills.length, 0);
  assert.equal(result.summary.mark5, null);
});
test("an incomplete closing sweep leaves visible residual exposure", () => {
  const r = book();
  Object.assign(r[1], { side: "S", price: 99.99, size: 100 });
  r.at(-1).bs = 5;
  const run = M.run(r, stock, passive, "Fixed");
  assert.equal(run.summary.qty, 95);
  assert.equal(run.fills.at(-1).size, 5);
  close(run.summary.net, 0.95);
});
test("stale and jump pauses clear quotes and expire outstanding markouts", () => {
  for (const [scene, expect] of [
    ["Feed outage", "Stale feed"],
    ["Price jump", "Jump pause"],
  ]) {
    const raw = M.sample(yen, scene, 47, 250),
      h = M.run(raw, yen, c).history;
    assert.equal(h[125].status, expect);
    assert.ok(h.slice(125, 131).every((x) => !x.bid && !x.ask));
  }
  const r = book(25);
  Object.assign(r[1], { side: "S", price: 99, size: 10 });
  Object.assign(r[2], { side: "S", price: 99, size: 10 });
  r.slice(2).forEach((x) => (x.seq += 8));
  const run = M.run(r, stock, passive, "Fixed");
  assert.equal(run.fills[0].m1, null);
  assert.equal(run.fills[0].m5, null);
  assert.equal(run.fills[0].m20, null);
  assert.equal(run.history[2].status, "Sequence gap");
  assert.equal(run.history[2].rb, null);
  assert.ok(!run.fills.some((f) => f.i === 2));
});
test("inventory relief reduces exposure only up to displayed depth", () => {
  const r = book(5);
  Object.assign(r[1], { side: "S", price: 99, size: 100, bs: 20 });
  const run = M.run(r, stock, { ...passive, inventory: 1 }, "Fixed");
  assert.deepEqual(
    run.fills.slice(0, 2).map((f) => [f.type, f.qty]),
    [
      ["Maker", 100],
      ["Hedge", 80],
    ],
  );
  close(run.summary.maxGross, 10001);
});
test("stops latch and suppress future passive fills", () => {
  for (const [kind, settings, at] of [
    ["Loss limit", { bps: 40, loss: 0.01 }],
    ["Drawdown limit", { bps: 40, drawdown: 0.01 }],
    ["Manual stop", {}, 128],
  ]) {
    const res = M.run(tape, yen, { ...c, ...settings }, "Fixed", at);
    const i = res.history.findIndex((r) => r.status === kind);
    assert.ok(i >= 0);
    assert.equal(res.summary.killed, kind);
    assert.ok(res.history.slice(i).every((h) => h.bid === null && h.ask === null));
    assert.ok(!res.fills.some((f) => f.i > i && f.type === "Maker"));
    if (at != null) assert.equal(i, at);
  }
  assert.equal(M.run(tape, yen, c, "Fixed", 0).fills.length, 0);
});
test("gross, quote age and rate limits are enforced", () => {
  assert.ok(M.run(tape, yen, { ...c, gross: 500 }).summary.maxGross <= 500);
  assert.ok(M.run(tape, yen, { ...c, rate: 1 }).history.some((h) => h.status === "Rate limit"));
  const expired = M.run(tape, yen, { ...c, ttl: 3 });
  assert.ok(expired.summary.rejects > 0);
  assert.equal(expired.fills.length, 0);
  assert.throws(() => M.validate({ ...c, latency: 0 }));
  assert.throws(() => M.validate({ ...c, queue: 1.2 }));
});
test("one-sided buying can withdraw only the exposed ask", () => {
  const r = book(100);
  r.slice(1).forEach((x) => Object.assign(x, { side: "B", price: 100.02, size: 400 }));
  assert.ok(
    M.run(r, stock, passive).history.some(
      (x) => x.status === "Ask withdrawn" && x.bid !== null && x.ask === null,
    ),
  );
});
test("later events cannot change earlier decisions", () => {
  const changed = tape.map((r, i) =>
    i < 650 ? r : { ...r, bid: r.bid + 1, ask: r.ask + 1, price: r.price + 1 },
  );
  for (const p of M.policies)
    assert.deepEqual(
      M.run(tape, yen, c, p).history.slice(0, 650),
      M.run(changed, yen, c, p).history.slice(0, 650),
    );
});
test("price observations count next midpoint only with valid time and market state", () => {
  const r = book(7);
  r[4].ask += 0.04;
  r[4].bid += 0.04;
  const data = M.observe(r, stock, passive);
  assert.equal(data.out[2].bid, null);
  assert.equal(data.out[3].next, "above");
  assert.equal(data.compared, 3);
  assert.equal(data.above, 1);
  assert.equal(data.out.at(-1).next, null);
  r[4].state = "TIME UNKNOWN";
  assert.equal(M.observe(r, stock, passive).compared, 0);
  r[4].state = "OPEN";
  r.slice(4).forEach((x) => (x.ms += 25000));
  const gap = M.observe(r, stock, passive);
  assert.equal(gap.compared, 0);
  assert.equal(gap.gaps, 1);
  assert.throws(() => M.observe([{ bid: 2, ask: 1, ms: 1 }], stock, passive));
});
test("matched synthetic sessions are reproducible", () => {
  const rows = [];
  for (const scene of M.scenarios)
    for (let i = 0; i < 5; i++) {
      const raw = M.sample(yen, scene, 4801 + rows.length);
      const a = M.run(raw, yen, c).summary,
        b = M.run(raw, yen, c, "Fixed").summary;
      rows.push({
        candidate: a.net,
        baseline: b.net,
        dd: a.worst,
        baseDD: b.worst,
        end: a.qty,
        baseEnd: b.qty,
      });
    }
  const stats = M.pairedStats(rows);
  assert.equal(stats.wins, 21);
  assert.equal(stats.residual, 3);
  assert.equal(stats.mean.toFixed(2), "13.76");
  assert.deepEqual(stats, M.pairedStats(rows));
  assert.equal(M.stressCases(c).length, 5);
});
