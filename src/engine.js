/* AXIOM Maker. Decisions use the current update and previously settled information.
   V47's inventory model and fixed spread are retained as comparison policies. */
const Maker = (() => {
  "use strict";
  const scenarios = [
    "Normal session",
    "Fast market",
    "Thin book",
    "Feed outage",
    "Price jump",
    "One-sided flow",
  ];
  const policies = ["Flow-aware", "Inventory", "Fixed"];
  const headers = "time,sequence,symbol,bid,ask,bid_size,ask_size,side,trade,size";
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const sum = (a) => a.reduce((t, v) => t + v, 0);
  const mean = (a) => (a.length ? sum(a) / a.length : null);
  const percentile = (a, p) =>
    a.length ? [...a].sort((x, y) => x - y)[Math.floor((a.length - 1) * p)] : null;
  const round = (x) => Number(x.toFixed(8));
  const usd = (inst, amount, mid) => amount / (inst.usdBase ? mid : 1);
  const perUnit = (inst, mid) => inst.mult * (inst.usdBase ? 1 : mid);
  function defaults(b) {
    const fx = b.group.includes("FX");
    return {
      size: 1,
      inventory: 5,
      gross: 1500000,
      loss: 250,
      drawdown: 350,
      latency: 1,
      queue: 0.6,
      gamma: 0.08,
      bps: fx ? 0.025 : 0,
      unitFee: fx ? 0 : b.group === "Futures" ? 1.5 : 0.001,
      gap: 2500,
      jump: 15,
      wide: 12,
      life: 8,
      rate: 40,
      half: 1.5,
      hedge: true,
      ttl: 1000,
    };
  }
  function validate(c) {
    for (const k of Object.keys(defaults({ group: "FX" }))) {
      if (k === "hedge") {
        if (typeof c[k] !== "boolean") throw Error("Check inventory reduction setting.");
        continue;
      }
      if (
        !Number.isFinite(c[k]) ||
        c[k] < 0 ||
        c[k] > 1e12 ||
        (!["queue", "bps", "unitFee"].includes(k) && !c[k])
      )
        throw Error("Check the " + k + " setting.");
    }
    if (
      ["size", "inventory", "latency", "life", "rate"].some((k) => !Number.isInteger(c[k])) ||
      c.size > c.inventory ||
      c.queue > 1 ||
      c.bps > 200 ||
      c.inventory > 1000 ||
      c.gamma > 10
    )
      throw Error("Use whole clips within the inventory limit and check the queue and fee settings.");
  }
  function random(seed) {
    let s = seed >>> 0;
    return () => {
      s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
      return (s + 0.5) / 4294967296;
    };
  }
  function sample(b, scene, seed = 48, n = 1500) {
    if (!scenarios.includes(scene)) throw Error("Unknown scenario.");
    const rng = random(seed),
      normal = () => Math.sqrt(-2 * Math.log(rng())) * Math.cos(Math.PI * 2 * rng());
    let now = Date.UTC(2026, 4, 14, 13, 30),
      center = b.anchor / b.tick,
      prev,
      rows = [];
    for (let i = 0; i < n; i++) {
      const shock = i === Math.floor(n / 2),
        window = i >= n / 2 && i < 0.75 * n;
      now += 45 + Math.floor(rng() * 125) + (scene === "Feed outage" && shock ? 8000 : 0);
      const burst = scene === "One-sided flow" && window;
      const sign = normal() + 0.35 * Math.sin(i / 23) + (burst ? 1.65 : 0) > 0 ? 1 : -1;
      const reach = Math.floor(Math.log(rng()) / Math.log(0.28));
      const size = (1 + Math.floor(rng() * 4) + reach) * b.unit;
      const price = i ? round((sign > 0 ? prev.ask : prev.bid) + sign * b.tick * reach) : 0;
      const r = rng(),
        thin = scene === "Thin book" && window,
        fast = scene === "Fast market" && window;
      const spread = (r < 0.21 ? 1 : r < 0.62 ? 2 : r < 0.92 ? 3 : 4) + (thin ? 6 : fast ? 3 : 0);
      const depth = () => b.unit * (thin ? 1 : 2 + Math.floor(8 * rng()));
      center +=
        (normal() * 0.72 + sign * (0.28 + 0.28 * reach)) * (fast ? 3.1 : 1) -
        (scene === "Price jump" && shock ? 45 : 0);
      const base = Math.round(center - spread / 2);
      prev = {
        ms: now,
        seq: i + 1,
        bid: round(base * b.tick),
        ask: round((base + spread) * b.tick),
        bs: depth(),
        as: depth(),
        side: i ? (sign > 0 ? "B" : "S") : "-",
        price,
        size: i ? size : 0,
      };
      rows.push(prev);
    }
    return rows;
  }
  function csvRows(source, symbol, b) {
    const lines = source
      .replace(/^\uFEFF/, "")
      .trim()
      .split(/\r?\n/);
    if (lines.shift().trim() !== headers || lines.length < 2 || lines.length > 50000)
      throw Error("Use the 10-column AXIOM tape header and 2 to 50,000 events.");
    let prev;
    return lines.map((line, i) => {
      const s = line.trim().split(","),
        vals = s.map(Number);
      const [time, , asset, , , , , side] = s,
        [, seq, , bid, ask, bs, as, , price, size] = vals;
      const ms = Date.parse(time.replace(" ", "T").replace(/(\.\d{3})\d+/, "$1"));
      const datePart = time.slice(0, 10);
      const validDate =
        /^\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(time) &&
        Number.isFinite(Date.parse(datePart)) &&
        new Date(datePart).toISOString().slice(0, 10) === datePart;
      const onGrid = (x) => Math.abs(x / b.tick - Math.round(x / b.tick)) < 1e-5;
      if (
        s.length !== 10 ||
        s.some((x) => !x.trim()) ||
        !Number.isFinite(ms) ||
        !validDate ||
        (!i && side !== "-") ||
        !/(Z|[+-]\d\d:\d\d)$/.test(time) ||
        asset !== symbol ||
        (prev && (prev.ms > ms || prev.seq >= seq)) ||
        ![seq, bs, as, size].every((x) => Number.isSafeInteger(x) && x >= 0) ||
        !bs ||
        !as ||
        ![bid, ask, price].every((x) => Number.isFinite(x) && x < 1e9 && x >= 0 && onGrid(x)) ||
        bid <= 0 ||
        ask <= bid ||
        !(side === "-" ? price === 0 && size === 0 : ["B", "S"].includes(side) && price > 0 && size > 0)
      )
        throw Error(
          "Invalid event at row " +
            (i + 2) +
            ". Check the symbol, UTC offset, tick grid, sizes and sequence.",
        );
      prev = { ms, seq, bid, ask, bs, as, side, price, size };
      return prev;
    });
  }
  function exportTape(rows, symbol) {
    return (
      headers +
      "\n" +
      rows
        .map((r) =>
          [
            new Date(r.ms).toISOString(),
            r.seq,
            symbol,
            r.bid,
            r.ask,
            r.bs,
            r.as,
            r.side,
            r.price,
            r.size,
          ].join(","),
        )
        .join("\n")
    );
  }

  function run(rows, b, c, policy = "Flow-aware", stopAt = Infinity) {
    validate(c);
    if (!policies.includes(policy) || !rows.length) throw Error("Choose a policy and a nonempty tape.");
    const smart = policy === "Flow-aware",
      adaptive = policy !== "Fixed",
      tick = b.tick,
      cap = b.unit * c.inventory;
    const history = [],
      fills = [],
      due = new Map(),
      pending = new Map(),
      updates = [],
      sides = [1, -1];
    let book = new Map(),
      qty = 0,
      edge = 0,
      move = 0,
      sweep = 0,
      fees = 0,
      peak = 0,
      killed = "",
      prev = null;
    let variance = 0.6,
      intensity = 0.5,
      deep = 0.15,
      adverse = 0,
      cool = 0,
      revisions = 0,
      flow = 0,
      fastVar = 0.6;
    let worst = 0,
      maxGross = 0,
      quoted = 0,
      stops = 0,
      paused = 0,
      rejects = 0;
    const adverseSide = { 1: 0, "-1": 0 },
      net = () => edge + move + sweep - fees;
    function clear() {
      book.clear();
      pending.clear();
    }
    function fill(i, type, sign, size, px, ref, decision) {
      const usdEdge = sign * usd(b, (ref - px) * size * b.mult, ref);
      const cost = (usd(b, px * size * b.mult, ref) * c.bps) / 10000 + size * c.unitFee;
      qty += sign * size;
      fees += cost;
      const f = {
        i,
        ms: rows[i].ms,
        type,
        side: sign === 1 ? "Buy" : "Sell",
        sign,
        size,
        price: px,
        reference: ref,
        fee: cost,
        edge: usdEdge,
        qty,
        decision,
        m1: null,
        m5: null,
        m20: null,
      };
      if (type === "Maker") {
        edge += usdEdge;
        for (const horizon of [1, 5, 20])
          due.set(i + horizon, [...(due.get(i + horizon) || []), [f, horizon]]);
      } else sweep += usdEdge;
      fills.push(f);
    }
    function checkRisk(mid) {
      maxGross = Math.max(maxGross, Math.abs(qty) * perUnit(b, mid));
      peak = Math.max(peak, net());
      if (killed) return;
      if (net() <= -c.loss) killed = "Loss limit";
      else if (peak - net() >= c.drawdown) killed = "Drawdown limit";
      else if (Math.abs(qty) * perUnit(b, mid) > c.gross + 1e-6) killed = "Notional limit";
    }
    rows.forEach((r, i) => {
      const mid = (r.bid + r.ask) / 2,
        spread = (r.ask - r.bid) / tick,
        prior = prev ? (prev.bid + prev.ask) / 2 : mid;
      const step = (mid - prior) / tick,
        gap = prev && r.seq !== prev.seq + 1;
      const stale = gap || (prev && r.ms - prev.ms > c.gap);
      if (stale) {
        clear();
        due.clear();
        flow = 0;
      }
      if (i >= stopAt && !killed) {
        killed = "Manual stop";
        clear();
      }
      // Only instructions decided on earlier events may interact with this print.
      if (pending.has(i)) {
        const arriving = pending.get(i);
        pending.delete(i);
        const next = new Map();
        for (const [s, a] of arriving) {
          const touch = s === 1 ? prev.bid : prev.ask,
            contra = s === 1 ? prev.ask : prev.bid;
          if (s * (a.p - contra) >= -1e-7 * tick || r.ms - a.ms > c.ttl) {
            rejects++;
            continue;
          }
          const old = book.get(s);
          if (old && old.p === a.p && i - old.i < c.latency + c.life && r.ms - old.ms <= c.ttl) {
            // A size decrease keeps the original queue position. Increases are deferred.
            old.size = Math.min(old.size, a.size);
            next.set(s, old);
            continue;
          }
          const ahead =
            Math.abs(a.p - touch) < 1e-7 * tick
              ? Math.ceil(c.queue * (s === 1 ? prev.bs : prev.as))
              : s * (a.p - touch) < 0
                ? Infinity
                : 0;
          next.set(s, { ...a, ahead });
        }
        book = next;
      }
      for (const [s, o] of book) if (i - o.i >= c.life + c.latency || r.ms - o.ms > c.ttl) book.delete(s);
      const rb = book.get(1)?.p ?? null,
        ra = book.get(-1)?.p ?? null;
      if (book.size) quoted++;
      if (!stale && !killed && prev && r.side !== "-") {
        const s = r.side === "S" ? 1 : -1,
          o = book.get(s);
        if (o && s * (o.p - r.price) >= -1e-7 * tick) {
          const through = s * (o.p - r.price) > 1e-7 * tick;
          const available = through ? r.size : Math.max(0, r.size - o.ahead);
          o.ahead = through ? 0 : Math.max(0, o.ahead - r.size);
          const moneyCap = Math.floor(c.gross / perUnit(b, prior));
          const amount = Math.floor(
            Math.min(o.size, available, Math.max(0, Math.min(cap, moneyCap) - s * qty)),
          );
          if (amount) {
            fill(i, "Maker", s, amount, o.p, prior, o.i);
            o.size -= amount;
          }
          if (!o.size || through) book.delete(s);
        }
      }
      move += usd(b, (mid - prior) * qty * b.mult, mid);
      for (const [f, h] of due.get(i) || []) {
        const mark = f.sign * (mid - f.price);
        f["m" + h] = usd(b, mark * f.size * b.mult, mid);
        if (h === 5) {
          const bad = clamp(-mark / tick, 0, 8);
          adverse = 0.9 * adverse + 0.1 * bad;
          adverseSide[f.sign] = 0.82 * adverseSide[f.sign] + 0.18 * bad;
        }
      }
      due.delete(i);
      variance = 0.95 * variance + 0.05 * Math.min(100, step ** 2);
      fastVar = 0.73 * fastVar + 0.27 * Math.min(144, step ** 2);
      const printed = prev && !stale && r.side !== "-";
      const through = printed && (r.side === "S" ? prev.bid - r.price : r.price - prev.ask) > 0.5 * tick;
      intensity = 0.97 * intensity + 0.03 * Number(!!printed);
      deep = 0.97 * deep + 0.03 * Number(!!through);
      const k = clamp(-Math.log(Math.max(0.005, deep / Math.max(intensity, 0.001))), 0.25, 4);
      flow =
        0.84 * flow + (printed ? 0.16 * (r.side === "B" ? 1 : -1) * Math.min(1, r.size / (b.unit * 2)) : 0);
      checkRisk(mid);
      if (stale || Math.abs(step) >= c.jump || spread > c.wide + 1e-7) cool = 6;
      let reason =
        killed ||
        (gap
          ? "Sequence gap"
          : stale
            ? "Stale feed"
            : Math.abs(step) >= c.jump
              ? "Jump pause"
              : spread > c.wide + 1e-7
                ? "Wide market"
                : cool
                  ? "Cooling down"
                  : "");
      cool = Math.max(0, cool - 1);
      if (reason) clear();
      const end = i === rows.length - 1,
        reduce = c.hedge && Math.abs(qty) >= 0.8 * cap;
      if (qty && !stale && (killed || end || (reduce && !reason))) {
        const aim = killed || end ? 0 : Math.floor(0.35 * cap);
        const amount = Math.min(Math.abs(qty) - aim, qty > 0 ? r.bs : r.as);
        fill(
          i,
          killed ? "Stop" : end ? "Close" : "Hedge",
          qty > 0 ? -1 : 1,
          amount,
          qty > 0 ? r.bid : r.ask,
          mid,
          i,
        );
        clear();
        checkRisk(mid);
        reason = killed || reason;
      }
      if (end) reason = reason || "End";
      const imbalance = (r.bs - r.as) / (r.bs + r.as),
        micro = mid + 0.5 * tick * spread * imbalance;
      const risk =
        c.gamma * (smart ? Math.max(variance, 0.6 * fastVar) : variance) * Math.min(12, c.life + 2);
      const costs = ((c.bps * mid) / 10000 + (c.unitFee * (b.usdBase ? mid : 1)) / b.mult) / tick;
      let center = mid,
        half = c.half;
      if (adaptive) {
        center = mid + 0.7 * (micro - mid) - tick * risk * (qty / b.unit);
        half =
          0.5 * risk +
          Math.log1p(c.gamma / k) / c.gamma +
          (smart ? 0 : adverse * 0.5) +
          costs +
          0.3 * Math.max(0, spread - 2) +
          0.4 * (1 - intensity);
      }
      // The new policy learns each side's loss after fills separately. It can
      // lower its size or pull the exposed side during persistent one-way flow.
      if (smart) center += tick * (0.75 * flow - 0.5 * (qty / cap) ** 3);
      const limit = Math.min(cap, Math.floor(c.gross / perUnit(b, mid)));
      const orders = new Map();
      let guard = "";
      for (const s of sides) {
        const pressure = Math.max(0, -s * flow);
        const widen = smart
          ? 0.65 * adverseSide[s] + 0.9 * pressure + 0.35 * Math.max(0, Math.sqrt(fastVar) - 1)
          : 0;
        const width = smart
          ? Math.max(half + widen, costs + 1 + pressure + (s * (center - mid)) / tick)
          : half;
        const px = round(
          s === 1
            ? Math.min(r.ask - tick, Math.floor(center / tick - width + 1e-7) * tick)
            : Math.max(r.bid + tick, Math.ceil(center / tick + width - 1e-7) * tick),
        );
        let amount = Math.min(c.size * b.unit, Math.max(0, limit - s * qty));
        if (adaptive && s * qty > 0)
          amount = Math.min(amount, Math.max(1, Math.floor(c.size * b.unit * (1 - Math.abs(qty) / cap))));
        if (smart && s * qty >= 0) {
          if (pressure > 0.64 || s * qty >= 0.85 * cap) {
            amount = 0;
            guard = s === 1 ? "Bid withdrawn" : "Ask withdrawn";
          } else if (amount) amount = Math.max(1, Math.floor(amount * (1 - 0.5 * pressure)));
        }
        if (amount > 0 && px > 0 && Math.abs(px - mid) / tick <= 50)
          orders.set(s, { p: px, size: amount, i, ms: r.ms });
      }
      while (updates.length && r.ms - updates[0] >= 1000) updates.shift();
      if (!reason && updates.length >= c.rate) reason = "Rate limit";
      if (!reason && !orders.size) {
        reason = "Size or price limit";
        clear();
      }
      if (!reason && i + c.latency >= rows.length) reason = "Run-off";
      if (!reason) {
        pending.set(i + c.latency, orders);
        updates.push(r.ms);
        revisions++;
      } else orders.clear();
      if (killed) stops++;
      if (reason && !["End", "Run-off"].includes(reason)) paused++;
      const dd = peak - net(),
        gross = Math.abs(qty) * perUnit(b, mid);
      worst = Math.max(worst, dd);
      maxGross = Math.max(maxGross, gross);
      history.push({
        i,
        ms: r.ms,
        seq: r.seq,
        mid,
        micro,
        center,
        rb,
        ra,
        bid: orders.get(1)?.p ?? null,
        ask: orders.get(-1)?.p ?? null,
        bidSize: orders.get(1)?.size || 0,
        askSize: orders.get(-1)?.size || 0,
        qty,
        gross,
        pnl: net(),
        edge,
        move,
        sweep,
        fees,
        dd,
        status: reason || guard || "Quoting",
        flow,
        imbalance,
        volatility: Math.sqrt(variance),
        bidRisk: adverseSide[1],
        askRisk: adverseSide[-1],
        revisions,
      });
      prev = r;
    });
    const passive = fills.filter((f) => f.type === "Maker");
    return {
      history,
      fills,
      summary: {
        policy,
        net: net(),
        worst,
        maxGross,
        fees,
        qty,
        passive: passive.length,
        coverage: quoted / rows.length,
        mark5: mean(passive.map((f) => f.m5).filter(Number.isFinite)),
        edge,
        move,
        sweep,
        killed,
        paused,
        rejects,
        revisions,
      },
    };
  }

  // Quote samples have no aggressor prints. Assess their spreads and volatility
  // in their own time units. They can never enter the execution ledger.
  function observe(samples, b, c, period = 0) {
    validate(c);
    let prev = null,
      variance = 0,
      count = 0,
      gaps = 0;
    const out = samples.map((r, i) => {
      if (
        ![r.bid, r.ask, r.ms].every(Number.isFinite) ||
        r.bid <= 0 ||
        r.ask <= r.bid ||
        (prev && r.ms < prev.ms)
      )
        throw Error("Invalid or unordered price observation.");
      const mid = (r.ask + r.bid) / 2,
        spread = (r.ask - r.bid) / b.tick;
      const step = prev ? (mid - prev.mid) / b.tick : 0;
      const broken = prev && r.ms - prev.ms > (period ? 1.5 * period : 15000);
      const invalid = r.state && !["OPEN", "OBSERVED"].includes(r.state);
      if (broken || invalid || prev?.invalid) {
        variance = 0;
        count = 0;
        if (broken) gaps++;
      } else if (prev) {
        variance = 0.9 * variance + 0.1 * step ** 2;
        count++;
      }
      const imbalance = r.bs > 0 && r.as > 0 ? (r.bs - r.as) / (r.bs + r.as) : 0;
      const ref = mid + 0.35 * (r.ask - r.bid) * imbalance;
      const minWidth = ((c.bps * mid) / 10000 + (c.unitFee * (b.usdBase ? mid : 1)) / b.mult) / b.tick + 1;
      const half = Math.max(minWidth, 0.5 * spread + 0.25 * Math.sqrt(variance));
      const state = invalid
        ? r.state
        : broken
          ? "Data gap"
          : spread > c.wide + 1e-5
            ? "Wide market"
            : count < 3
              ? "Warming up"
              : "Model only";
      const point = {
        i,
        ms: r.ms,
        mid,
        spread,
        invalid,
        vol: Math.sqrt(variance),
        state,
        bid:
          state === "Model only" && ref > half * b.tick
            ? round(Math.floor(ref / b.tick - half + 1e-7) * b.tick)
            : null,
        ask:
          state === "Model only" && ref > half * b.tick
            ? round(Math.ceil(ref / b.tick + half - 1e-7) * b.tick)
            : null,
      };
      prev = point;
      return point;
    });
    // Evaluate only the following valid observation. Skip unknown time, gaps,
    // closed quotes and missing future observations. No trade or price inference.
    let compared = 0,
      above = 0,
      below = 0;
    out.forEach((q, i) => {
      const next = out[i + 1],
        r = samples[i + 1];
      q.next = null;
      if (
        q.bid === null ||
        !next ||
        (r.state && !["OPEN", "OBSERVED"].includes(r.state)) ||
        next.ms <= q.ms ||
        next.ms - q.ms > (period ? 1.5 * period : 15000)
      )
        return;
      compared++;
      if (next.mid > q.ask + b.tick * 1e-6) {
        above++;
        q.next = "above";
      } else if (next.mid < q.bid - b.tick * 1e-6) {
        below++;
        q.next = "below";
      } else q.next = "inside";
    });
    return {
      out,
      gaps,
      compared,
      above,
      below,
      median: percentile(
        out.map((r) => r.spread),
        0.5,
      ),
      p95: percentile(
        out.map((r) => r.spread),
        0.95,
      ),
    };
  }
  function stressCases(c) {
    const doubled = { ...c, bps: 2 * c.bps, unitFee: 2 * c.unitFee };
    return [
      ["Base", c],
      ["Double fees", doubled],
      ["Extra delay", { ...c, latency: c.latency + 2 }],
      ["Full queue", { ...c, queue: 1 }],
      ["Combined", { ...doubled, latency: c.latency + 2, queue: 1 }],
    ];
  }
  function pairedStats(rows) {
    const deltas = rows.map((r) => r.candidate - r.baseline),
      rng = random(4687);
    const boot = Array.from({ length: 1000 }, () =>
      mean(deltas.map(() => deltas[Math.floor(rng() * deltas.length)])),
    );
    return {
      mean: mean(deltas),
      wins: deltas.filter((x) => x > 1e-9).length,
      low: percentile(boot, 0.025),
      high: percentile(boot, 0.975),
      worst: Math.min(...deltas),
      draw: mean(rows.map((r) => r.dd - r.baseDD)),
      residual: rows.filter((r) => r.end !== 0 || r.baseEnd !== 0).length,
    };
  }
  return {
    scenarios,
    policies,
    defaults,
    validate,
    sample,
    csvRows,
    exportTape,
    run,
    observe,
    stressCases,
    pairedStats,
    percentile,
    mean,
    clamp,
  };
})();
if (typeof module !== "undefined" && module.exports) module.exports = Maker;
