(() => {
  "use strict";
  const $ = (id) => document.getElementById(id),
    all = (s) => [...document.querySelectorAll(s)],
    M = Maker;
  const set = (id, v) => {
      $(id).textContent = v;
    },
    html = (id, v) => {
      $(id).innerHTML = v;
    },
    show = (id, on) => {
      $(id).hidden = !on;
    };
  const options = (id, names) => $(id).replaceChildren(...names.map((s) => new Option(s, s)));
  const num = (x, n = 0) =>
    Number.isFinite(x)
      ? x.toLocaleString("en-US", { minimumFractionDigits: n, maximumFractionDigits: n })
      : "—";
  const money = (v, n = 2) => (v == null ? "—" : (v < 0 ? "−" : "") + "$" + num(Math.abs(v), n));
  const ink = (v) => (v == null || Math.abs(v) < 1e-9 ? "" : v > 0 ? "good" : "bad");
  const color = (s, v) => '<span class="' + ink(v) + '">' + s + "</span>",
    cash = (v, n) => color(money(v, n), v);
  const tickDigits = () => Math.max(0, Math.round(-Math.log10(inst.tick))),
    px = (v, extra = 0) => num(v, tickDigits() + extra);
  const pct = (v, n = 1) => num(v * 100, n) + "%",
    clock = (ms) => new Date(ms).toISOString().slice(11, 23);
  const dateTime = (ms) => new Date(ms).toISOString().slice(0, 19).replace("T", " ") + " UTC";
  const row = (k, v) => '<div class="row"><span>' + k + "</span><b>" + v + "</b></div>";
  const metricCells = (items) =>
    items
      .map(
        ([l, v, h, cls]) =>
          "<div><span>" +
          l +
          '</span><strong class="' +
          (cls || "") +
          '">' +
          v +
          "</strong><small>" +
          h +
          "</small></div>",
      )
      .join("");
  const cards = (items) => '<div class="metrics">' + metricCells(items) + "</div>";
  const metrics = (id, items) => html(id, metricCells(items));
  const table = (cols, rows, chosen = -1) =>
    "<table><thead><tr>" +
    cols.map((s) => "<th>" + s + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (cells, i) =>
          "<tr" +
          (i === chosen ? ' class="chosen"' : "") +
          ">" +
          cells.map((s) => "<td>" + s + "</td>").join("") +
          "</tr>",
      )
      .join("") +
    "</tbody></table>";
  const csv = (items) => {
    if (!items.length) return "";
    const keys = Object.keys(items[0]);
    return [keys.join(","), ...items.map((r) => keys.map((k) => r[k] ?? "").join(","))].join("\n");
  };
  function save(name, body, type = "text/csv") {
    const link = document.createElement("a"),
      url = URL.createObjectURL(new Blob([body], { type }));
    link.href = url;
    link.download = "AXIOM_" + sym.replace("/", "") + "_" + name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }
  const drop = (id, fn) => $(id).addEventListener("change", fn);
  let sym,
    inst,
    cfg,
    seed = 48,
    imported = null,
    tape,
    runs,
    selected,
    policy,
    scene,
    stop = Infinity,
    cursor = 0,
    chart = "price",
    page = "quotes",
    timer = null,
    logPage = 0;
  let tests = [],
    batch = [],
    epoch = 0;
  const blue = "#86abff",
    mint = "#64e4be",
    rose = "#ff8495",
    amber = "#efbd72",
    ice = "#dae6f5";
  const strategies = { "Flow-aware": mint, Inventory: blue, Fixed: amber };
  function context() {
    const observing = page === "data";
    show("controls", !observing);
    show("connection", observing);
    html(
      "context",
      observing
        ? "<b>OBSERVATION ONLY</b><span>NO SIMULATED FILLS</span>"
        : "<b>" +
            (scene === "CSV" ? "IMPORTED EVENTS" : "SYNTHETIC REPLAY") +
            "</b><span>" +
            num(tape.length) +
            " EVENTS</span><span>" +
            (scene === "CSV" ? "LOCAL FILE" : "SEED " + seed) +
            "</span><span>FULL SESSION · USD</span>",
    );
    const msg = Number.isFinite(stop)
      ? "Manual stop at event " + num(stop + 1) + ". Reset the stop to restore quoting."
      : selected.summary.killed
        ? selected.summary.killed + " reached. Quoting stopped for this replay."
        : "";
    show("notice", !observing && !!msg);
    set(
      "notice",
      msg +
        (selected.summary.qty
          ? " Remaining position of " + num(selected.summary.qty) + " units at the last midpoint."
          : ""),
    );
  }
  function visit(name) {
    pause();
    if (page === "data" && name !== page) endWatch();
    page = name;
    all("article").forEach((a) => (a.hidden = a.id !== page));
    all("nav button").forEach((b) =>
      b.dataset.page === page ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"),
    );
    context();
    if (page === "quotes") inspect();
    else if (page === "data") feedDraw();
    else if (page === "ledger") ledger();
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      endWatch();
      pause();
    }
  });
  all("nav button").forEach((b) => (b.onclick = () => visit(b.dataset.page)));
  $("goStress").onclick = () => {
    visit("stress");
    scrollTo(0, 0);
  };
  $("help").onclick = () => {
    pause();
    $("guide").showModal();
  };
  $("dismiss").onclick = () => $("guide").close();
  function changeSymbol() {
    sym = $("symbol").value;
    inst = MARKETS[sym];
    cfg = M.defaults(inst);
    imported = null;
    set("label", inst.name);
    set("spec", inst.group + "  ·  Tick " + inst.tick + "  ·  Clip " + num(inst.unit));
    options("scenario", M.scenarios);
    replay(true);
    sources(true);
  }
  function replay(reset = false, keepStop = false, preserveBatch = false) {
    pause();
    epoch++;
    tests = [];
    if (!preserveBatch) batch = [];
    logPage = 0;
    if (!keepStop) stop = Infinity;
    scene = $("scenario").value;
    policy = $("policy").value;
    tape = scene === "CSV" ? imported : M.sample(inst, scene, seed);
    runs = M.policies.map((p) => M.run(tape, inst, cfg, p, stop));
    selected = runs.find((r) => r.summary.policy === policy);
    if (reset)
      cursor =
        scene === "Normal session" || scene === "CSV"
          ? Math.max(0, tape.length - 3)
          : Math.floor(tape.length / 2);
    $("cursor").max = tape.length - 1;
    cursor = Math.min(cursor, tape.length - 1);
    $("stop").textContent = Number.isFinite(stop) ? "Reset stop" : "Stop at cursor";
    const s = selected.summary;
    metrics("metrics", [
      ["Net P&L", money(s.net), money(s.fees) + " in fees", ink(s.net)],
      ["Max drawdown", money(s.worst), "Peak to trough"],
      ["Passive fills", num(s.passive), num(s.revisions) + " quote updates"],
      ["5-event markout", money(s.mark5, 3), "Mean per resolved fill", ink(s.mark5)],
      ["Quote coverage", pct(s.coverage), "Any resting side"],
    ]);
    html(
      "compare",
      table(
        ["Policy", "Net P&L", "Max drawdown", "Fills", "Markout · 5", "End units"],
        runs.map(({ summary: x }) => [
          x.policy + (x.killed ? ' <span class="warn">■</span>' : ""),
          cash(x.net),
          money(x.worst),
          num(x.passive),
          cash(x.mark5, 3),
          num(x.qty),
        ]),
        M.policies.indexOf(policy),
      ),
    );
    const delta = s.net - runs[2].summary.net;
    html(
      "summary",
      "<b>" +
        policy +
        "</b> &nbsp; " +
        (policy === "Fixed"
          ? "This is the fixed-spread benchmark."
          : cash(delta) + " versus Fixed on this session.") +
        " &nbsp; " +
        num(s.paused) +
        " events paused. " +
        num(s.rejects) +
        " arriving quotes rejected. " +
        (s.qty
          ? '<span class="warn">Exit incomplete. Net P&amp;L includes open exposure.</span>'
          : "The session finished flat.") +
        (runs.some((r) => r.summary.killed) ? ' <span class="warn">■ Stop triggered</span>' : ""),
    );
    riskLog();
    context();
    if (preserveBatch) {
      set("cases", "");
      findings();
    } else resetTests();
    if (page === "ledger") ledger();
    if (page === "quotes") inspect();
  }
  function riskLog() {
    const rows = [];
    selected.history.forEach((q, i) => {
      if (["Quoting", "End", "Run-off", "Cooling down"].includes(q.status)) return;
      const prev = rows.at(-1);
      if (prev && prev.end === i - 1 && prev.start.status === q.status) prev.end = i;
      else rows.push({ start: q, end: i });
    });
    const events = rows
      .slice(0, 200)
      .map(({ start: q, end }) => [
        '<button class="link" data-risk="' + q.i + '">#' + num(q.i + 1) + " ↗</button>",
        clock(q.ms),
        q.status,
        num(end - q.i + 1),
        num(q.qty),
        cash(q.pnl),
      ]);
    html(
      "riskLog",
      events.length
        ? table(
            ["First event", "UTC", "Reason", "Duration · events", "Units at start", "Net at start"],
            events,
          ) + (rows.length > 200 ? "First 200 groups shown. Export the full audit to see all events." : "")
        : "No pauses or withdrawals during this session.",
    );
    all("[data-risk]").forEach(
      (b) =>
        (b.onclick = () => {
          chart = "price";
          mode("chart", chart);
          seek(+b.dataset.risk);
          $("quotes").scrollIntoView();
        }),
    );
  }
  const reasons = {
    "Stale feed": "The update took too long. Resting quotes and delayed instructions were cleared.",
    "Sequence gap": "One or more updates are missing. The maker clears its orders before resuming.",
    "Jump pause": "The midpoint moved at least the configured jump limit. The maker paused.",
    "Cooling down": "Waiting for more consecutive updates before quoting again.",
    "Wide market": "The market spread exceeds the configured limit.",
    "Rate limit": "Update budget exhausted. Older resting quotes can still fill until they expire.",
    "Size or price limit": "No quote fits the size, notional and price limits.",
    "Bid withdrawn": "Buying more would increase exposure to selling pressure or a long position.",
    "Ask withdrawn": "Selling more would increase exposure to buying pressure or a short position.",
    "Run-off": "There is too little time left for a new quote to arrive.",
    End: "The last event cancels quotes and attempts to close any position at the displayed price.",
  };
  function inspect() {
    const q = selected.history[cursor],
      r = tape[cursor],
      cap = cfg.inventory * inst.unit;
    const quoteBox = (side, v, sz, cls) =>
      '<div class="' +
      cls +
      '"><label>NEW ' +
      side +
      "</label><strong>" +
      px(v) +
      "</strong><small>" +
      (v ? num(sz) + " units" : "Withheld") +
      "</small></div>";
    let reason = reasons[q.status] || "Quoting has stopped. Remaining inventory can only be reduced.";
    if (q.status === "Quoting") {
      reason =
        policy === "Fixed"
          ? "The fixed policy places quotes around the market midpoint."
          : "The center is " +
            num(Math.abs(q.center - q.mid) / inst.tick, 2) +
            " ticks " +
            (q.center >= q.mid ? "above" : "below") +
            " the midpoint after adjusting for depth and inventory" +
            (policy === "Flow-aware" ? " and recent trades." : ".");
    }
    const detail = $("inspector").querySelector("details")?.open;
    const inputs =
      '<details class="decisionInfo"' +
      (detail ? " open" : "") +
      "><summary>Pricing inputs</summary>" +
      row("Midpoint", px(q.mid, 1)) +
      row("Depth-weighted price", px(q.micro, 2)) +
      row("Quote center", px(q.center, 2)) +
      (policy === "Flow-aware"
        ? row("Buy / sell penalty · ticks", num(0.65 * q.bidRisk, 2) + " / " + num(0.65 * q.askRisk, 2)) +
          "<small>Each side widens after recent trades on that side moved against the maker over five events.</small>"
        : "") +
      "</details>";
    html(
      "inspector",
      '<div class="bar"><h2>Quote decision</h2><span class="' +
        (q.status === "Quoting" ? "good" : "warn") +
        '">' +
        q.status +
        '</span></div><div class="bbo">' +
        quoteBox("BID", q.bid, q.bidSize, "good") +
        quoteBox("ASK", q.ask, q.askSize, "bad") +
        "</div>" +
        row("Market bid / ask", px(r.bid) + " / " + px(r.ask)) +
        row("Resting before trade", px(q.rb) + " / " + px(q.ra)) +
        row(
          "Recent flow",
          Math.abs(q.flow) < 0.005
            ? "Balanced"
            : pct(Math.abs(q.flow), 0) + (q.flow > 0 ? " buying" : " selling"),
        ) +
        row("Volatility", num(q.volatility, 2) + " ticks") +
        row("Time · UTC", clock(q.ms)) +
        "<p>" +
        reason +
        "</p>" +
        inputs,
    );
    function track(label, value, cap, fmt) {
      const n = M.clamp((Math.abs(value) / cap) * 100, 0, 100);
      return (
        row(label, fmt(value) + " / " + fmt(cap)) +
        '<div class="track"><span style="width:' +
        n +
        "%;background:" +
        (n >= 80 ? rose : n >= 60 ? amber : mint) +
        '"></span></div>'
      );
    }
    html(
      "limits",
      track("Units", q.qty, cap, (v) => num(v)) +
        track("Gross", q.gross, cfg.gross, (v) => money(v, 0)) +
        track("Drawdown", q.dd, cfg.drawdown, (v) => money(v)) +
        '<div class="row"><span>P&amp;L at cursor</span><b>' +
        cash(q.pnl) +
        "</b></div>",
    );
    set("count", num(cursor + 1) + " / " + num(tape.length));
    $("cursor").value = cursor;
    $("back").disabled = !cursor;
    $("next").disabled = cursor >= tape.length - 1;
    draw();
  }
  function pause() {
    clearInterval(timer);
    timer = null;
    set("play", "▶");
    $("play").setAttribute("aria-label", "Play replay");
  }
  function seek(index) {
    pause();
    cursor = M.clamp(index, 0, tape.length - 1);
    inspect();
  }
  $("play").onclick = () => {
    if (timer) {
      pause();
      return;
    }
    if (cursor >= tape.length - 4) cursor = 0;
    set("play", "Ⅱ");
    $("play").setAttribute("aria-label", "Pause replay");
    timer = setInterval(() => {
      cursor = Math.min(tape.length - 1, cursor + Number($("speed").value));
      inspect();
      if (cursor === tape.length - 1) pause();
    }, 100);
  };
  $("cursor").oninput = (e) => seek(+e.target.value);
  $("back").onclick = () => seek(cursor - 1);
  $("next").onclick = () => seek(cursor + 1);
  $("chart").onkeydown = (e) => {
    if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
      e.preventDefault();
      seek(cursor + (e.key === "ArrowLeft" ? -1 : 1));
    }
  };
  $("stop").onclick = () => {
    stop = Number.isFinite(stop) ? Infinity : cursor;
    replay(false, true);
  };
  drop("scenario", () => replay(true));
  drop("symbol", changeSymbol);
  drop("policy", () => replay(false, true));
  function mode(key, value) {
    all("[data-" + key + "]").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset[key] === value)),
    );
  }
  all("[data-chart]").forEach(
    (b) =>
      (b.onclick = () => {
        chart = b.dataset.chart;
        mode("chart", chart);
        draw();
      }),
  );

  /* Render at device resolution. Event index is the x axis, even across time gaps. */
  function plot(feed, series, start, end, format, timeAt, markers = [], stepped = false) {
    const canvas = $(feed ? "feedChart" : "chart"),
      tip = $(feed ? "feedTip" : "tip"),
      ctx = canvas.getContext("2d");
    const w = canvas.clientWidth,
      h = canvas.clientHeight,
      dpr = Math.min(3, devicePixelRatio || 1);
    if (!w || !h) return;
    tip.hidden = true;
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    ctx.scale(dpr, dpr);
    const n = end - start + 1;
    let lo = Infinity,
      hi = -Infinity;
    for (const [, , value] of series)
      for (let i = start; i <= end; i++) {
        const a = value(i);
        if (a != null) {
          lo = Math.min(a, lo);
          hi = Math.max(a, hi);
        }
      }
    for (const f of markers) {
      lo = Math.min(lo, f.price);
      hi = Math.max(hi, f.price);
    }
    if (!Number.isFinite(lo)) return;
    const pad = hi === lo ? (stepped ? inst.tick : Math.max(0.01, Math.abs(hi) * 0.001)) : (hi - lo) * 0.1;
    hi += pad;
    lo -= pad;
    ctx.font = "11px ui-monospace, monospace";
    const left = Math.max(ctx.measureText(format(lo)).width, ctx.measureText(format(hi)).width) + 13,
      right = w - 10,
      base = h - 29;
    const x = (i) => (n === 1 ? (right + left) / 2 : left + ((i - start) / (n - 1)) * (right - left)),
      y = (v) => base - ((base - 10) * (v - lo)) / (hi - lo);
    ctx.fillStyle = "#92a9bf";
    ctx.lineWidth = 1;
    ctx.textBaseline = "middle";
    ctx.strokeStyle = "#243445";
    function line(a, b, c, d) {
      ctx.beginPath();
      ctx.moveTo(a, b);
      ctx.lineTo(c, d);
      ctx.stroke();
    }
    for (let k = 0; k <= 5; k++) {
      const v = lo + (hi - lo) * (k / 5),
        p = Math.round(y(v)) + 0.5;
      ctx.textAlign = "right";
      ctx.fillText(format(v), left - 10, p);
      line(left, p, right, p);
    }
    const count = Math.max(1, Math.min(n - 1, Math.floor((right - left) / (feed ? 85 : 76))));
    for (let k = 0; k <= (n === 1 ? 0 : count); k++) {
      const i = start + Math.round(((n - 1) * k) / count);
      ctx.textAlign = n === 1 ? "center" : k === 0 ? "left" : k === count ? "right" : "center";
      ctx.fillText(feed ? clock(timeAt(i)).slice(0, 8) : "#" + num(i + 1), x(i), h - 10);
    }
    if (lo < 0 && hi > 0) {
      ctx.strokeStyle = "#5d7387";
      ctx.setLineDash([3, 4]);
      line(left, y(0), right, y(0));
      ctx.setLineDash([]);
    }
    for (const [, color, value] of series) {
      ctx.beginPath();
      ctx.strokeStyle = color;
      ctx.lineWidth = n > 500 ? 1.15 : 1.6;
      ctx.lineJoin = "round";
      let prior = null;
      for (let i = start; i <= end; i++) {
        const v = value(i);
        if (v !== null) {
          if (prior === null) ctx.moveTo(x(i), y(v));
          else if (stepped) ctx.lineTo(x(i), y(prior));
          ctx.lineTo(x(i), y(v));
          if (n === 1) ctx.arc(x(i), y(v), 3, 0, 7);
        }
        prior = v;
      }
      ctx.stroke();
    }
    markers.forEach((f) => {
      ctx.beginPath();
      ctx.fillStyle = f.type !== "Maker" ? amber : f.sign > 0 ? mint : rose;
      ctx.arc(x(f.i), y(f.price), 4, 0, 7);
      ctx.fill();
      ctx.strokeStyle = "#101b27";
      ctx.lineWidth = 1.5;
      ctx.stroke();
    });
    if (!feed) {
      ctx.strokeStyle = "#b9cce2a0";
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 4]);
      line(x(cursor), 8, x(cursor), base);
      ctx.setLineDash([]);
    }
    const index = (e) =>
      M.clamp(Math.round(start + ((e.offsetX - left) / (right - left)) * (n - 1)), start, end);
    canvas.onpointermove = (e) => {
      const i = index(e);
      tip.innerHTML =
        "<b>#" +
        num(i + 1) +
        " · " +
        clock(timeAt(i)) +
        "</b>" +
        series
          .map(([l, c, v]) => '<br><span style="color:' + c + '">' + l + "</span> &nbsp; " + format(v(i)))
          .join("");
      tip.hidden = false;
      tip.style.top = "6px";
      tip.style.left =
        M.clamp(
          x(i) + 16 + tip.offsetWidth > w ? x(i) - tip.offsetWidth - 12 : x(i) + 12,
          0,
          w - tip.offsetWidth,
        ) + "px";
    };
    canvas.onpointerleave = () => (tip.hidden = true);
    if (!feed) canvas.onclick = (e) => seek(index(e));
    html(
      feed ? "feedLegend" : "legend",
      series.map(([l, c]) => '<span><i style="background:' + c + '"></i>' + l + "</span>").join("") +
        (stepped && !feed ? "<span>● Fills</span>" : ""),
    );
  }
  function draw() {
    if (page !== "quotes") return;
    const price = chart === "price",
      position = chart === "position",
      q = selected.history;
    const end = price ? Math.min(tape.length - 1, Math.max(110, cursor + 14)) : tape.length - 1,
      start = price ? Math.max(0, end - 110) : 0;
    const series = price
      ? [
          ["Proposed bid", mint, (i) => q[i].bid],
          ["Proposed ask", rose, (i) => q[i].ask],
          ["Midpoint", ice, (i) => q[i].mid],
        ]
      : runs.map(({ summary: s, history: h }) => [
          s.policy,
          strategies[s.policy],
          (i) => (position ? h[i].qty : h[i].pnl),
        ]);
    set("chartHeading", price ? "Quote replay" : position ? "Position · units" : "Net P&L · USD");
    plot(
      false,
      series,
      start,
      end,
      price ? (v) => px(v, 1) : position ? (v) => num(v) : (v) => money(v),
      (i) => q[i].ms,
      price ? selected.fills.filter((f) => f.i >= start && f.i <= end) : [],
      price,
    );
  }
  window.addEventListener("resize", () => {
    if (page === "quotes") draw();
    if (page === "data") feedDraw();
  });
  const fields = {
    size: "Order size · clips",
    inventory: "Position cap · clips",
    gross: "Gross cap · USD",
    loss: "Loss stop · USD",
    drawdown: "Drawdown stop · USD",
    latency: "Delay · events",
    queue: "Queue ahead · 0 to 1",
    gamma: "Inventory penalty",
    bps: "Fee · basis points",
    unitFee: "Fee · USD per unit",
    gap: "Feed gap · ms",
    jump: "Jump pause · ticks",
    wide: "Max spread · ticks",
    life: "Quote life · events",
    rate: "Updates per second",
    half: "Fixed half-spread · ticks",
    ttl: "Quote age · ms",
  };
  function fillForm(defaults = false) {
    const values = defaults ? M.defaults(inst) : cfg;
    html(
      "params",
      Object.entries(fields)
        .map(
          ([k, l]) =>
            "<label>" +
            l +
            '<input type="number" required min="0" step="any" id="p_' +
            k +
            '" value="' +
            values[k] +
            '"></label>',
        )
        .join(""),
    );
    $("hedge").checked = values.hedge;
    $("seed").value = defaults ? 48 : seed;
    $("upload").value = "";
    show("forget", !!imported);
    set("configError", "");
  }
  $("settings").onclick = () => {
    pause();
    fillForm();
    set(
      "configDesc",
      "One clip is " +
        num(inst.unit) +
        " units of " +
        sym +
        ". Applying settings starts a fresh replay and clears the manual stop.",
    );
    $("config").showModal();
    $("config").scrollTop = 0;
  };
  $("close").onclick = () => $("config").close();
  $("reset").onclick = () => fillForm(true);
  $("tape").onclick = () => save("events.csv", M.exportTape(tape, sym));
  $("forget").onclick = () => {
    imported = null;
    options("scenario", M.scenarios);
    $("config").close();
    replay(true);
  };
  $("settingsForm").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const next = Object.fromEntries(Object.keys(fields).map((k) => [k, $("p_" + k).valueAsNumber]));
      next.hedge = $("hedge").checked;
      M.validate(next);
      if (next.bps > 100) throw Error("Use fees from 0 to 100 basis points before doubling costs.");
      const newSeed = $("seed").valueAsNumber;
      if (!Number.isInteger(newSeed) || newSeed < 1 || newSeed > 1e6)
        throw Error("Choose a seed from 1 to 1,000,000.");
      const file = $("upload").files[0];
      if (file) {
        if (file.size > 10000000) throw Error("Files can be at most 10 MB.");
        const rows = M.csvRows(await file.text(), sym, inst);
        if (!$("config").open) return;
        imported = rows;
        options("scenario", [...M.scenarios, "CSV"]);
        $("scenario").value = "CSV";
      }
      cfg = next;
      seed = newSeed;
      $("config").close();
      replay(true);
      clearFeed();
    } catch (err) {
      set("configError", err.message);
    }
  };
  function ledger() {
    const s = selected.summary,
      passive = selected.fills.filter((f) => f.type === "Maker");
    metrics("ledgerCards", [
      ["Passive edge", money(s.edge), "At the prior midpoint", ink(s.edge)],
      ["Inventory P&L", money(s.move), "Between updates", ink(s.move)],
      ["Exit & hedge", money(s.sweep), "Against midpoint", ink(s.sweep)],
      ["Fees", money(s.fees), "Deducted from P&L"],
      ["Net P&L", money(s.net), "Includes open exposure", ink(s.net)],
    ]);
    html(
      "markout",
      table(
        ["Side", "Fills", "+1 event", "+5 events", "+20 events"],
        ["Buy", "Sell", "Both"].map((side) => {
          const fills = passive.filter((f) => side === "Both" || f.side === side);
          return [
            side,
            num(fills.length),
            ...[1, 5, 20].map((n) => {
              const a = fills.map((f) => f["m" + n]).filter(Number.isFinite);
              return cash(M.mean(a), 3) + ' <span class="muted">(' + num(a.length) + ")</span>";
            }),
          ];
        }),
      ),
    );
    const kind = $("filter").value,
      fills = selected.fills.filter((f) => kind === "All fills" || f.type === kind),
      pages = Math.max(1, Math.ceil(fills.length / 15));
    logPage = M.clamp(logPage, 0, pages - 1);
    html(
      "journal",
      fills.length
        ? table(
            ["Decision", "Fill event", "Type", "Side", "Units", "Price", "Fee", "Position", "Markout · 5"],
            fills
              .slice(logPage * 15, logPage * 15 + 15)
              .map((f) => [
                '<button class="link" data-jump="' +
                  f.decision +
                  '">#' +
                  num(f.decision + 1) +
                  " ↗</button>",
                num(f.i + 1),
                f.type,
                color(f.side, f.sign),
                num(f.size),
                px(f.price),
                money(f.fee, 3),
                num(f.qty),
                cash(f.m5, 3),
              ]),
          )
        : "No matching fills in this replay.",
    );
    set("pageNum", num(fills.length) + " fills · Page " + (logPage + 1) + " / " + pages);
    $("prevPage").disabled = !logPage;
    $("nextPage").disabled = logPage === pages - 1;
    $("fillsExport").disabled = !selected.fills.length;
    all("[data-jump]").forEach(
      (b) =>
        (b.onclick = () => {
          cursor = +b.dataset.jump;
          chart = "price";
          mode("chart", chart);
          visit("quotes");
          scrollTo(0, 0);
        }),
    );
  }
  drop("filter", () => {
    logPage = 0;
    ledger();
  });
  $("prevPage").onclick = () => {
    logPage--;
    ledger();
  };
  $("nextPage").onclick = () => {
    logPage++;
    ledger();
  };
  $("fillsExport").onclick = () =>
    save(
      "fills.csv",
      csv(
        selected.fills.map(({ i, decision, ...rest }) => ({
          symbol: sym,
          policy,
          event: i + 1,
          decision: decision + 1,
          ...rest,
        })),
      ),
    );
  $("audit").onclick = () =>
    save(
      "audit.json",
      JSON.stringify({
        version: 48,
        symbol: sym,
        inst,
        scene,
        seed: scene === "CSV" ? null : seed,
        cfg,
        policy,
        stopIndex: stop,
        indexBase: 0,
        tape,
        policies: runs.map((r) => r.summary),
        result: selected,
      }),
      "application/json",
    );

  /* Validation uses matched sessions. The manual stop is local to Quote desk. */
  function comparison(data, c, label, seed = null) {
    const baseline = $("baseline").value;
    const a = M.run(data, inst, c, policy).summary,
      b = M.run(data, inst, c, baseline).summary;
    return {
      symbol: sym,
      policy,
      benchmark: baseline,
      scene: M.scenarios.includes(label) ? label : scene,
      label,
      seed,
      candidate: a.net,
      baseline: b.net,
      delta: a.net - b.net,
      dd: a.worst,
      baseDD: b.worst,
      end: a.qty,
      baseEnd: b.qty,
      passive: a.passive,
      baseFills: b.passive,
      stop: a.killed,
      baseStop: b.killed,
      fees: a.fees,
      baseFees: b.fees,
      ...c,
    };
  }
  function resetTests() {
    const saved = $("baseline").value;
    options(
      "baseline",
      ["Fixed", "Inventory", "Flow-aware"].filter((x) => x !== policy),
    );
    if (saved && saved !== policy) $("baseline").value = saved;
    $("testExport").disabled = true;
    $("batch").disabled = false;
    $("runTests").disabled = false;
    set("batchOut", "");
    set("cases", "");
    findings();
  }
  drop("baseline", () => {
    epoch++;
    tests = [];
    batch = [];
    resetTests();
  });
  function findings() {
    const b = $("baseline").value;
    const data = [["Current comparison", policy + " vs " + b]];
    if (tests.length) {
      const worst = tests.reduce((a, b) => (a.delta < b.delta ? a : b));
      data.push(["Lowest relative result", worst.label + " · " + money(worst.delta)]);
      data.push([
        "Cases with lower net P&L",
        tests.filter((x) => x.delta < 0).length + " of " + tests.length,
      ]);
    }
    if (batch.length === 30) {
      const stats = M.pairedStats(batch);
      data.push([
        "Sessions with either policy stopped",
        batch.filter((x) => x.stop || x.baseStop).length + " of 30",
      ]);
      data.push(["Sessions with open exposure at the end", stats.residual + " of 30"]);
      const flat = batch.filter((r) => !r.end && !r.baseEnd);
      data.push([
        "Mean net difference when both finish flat",
        money(M.mean(flat.map((r) => r.delta))) + " · " + flat.length + " pairs",
      ]);
      data.push(["Worst net difference in one session", money(stats.worst)]);
    }
    html(
      "findings",
      data.map(([k, v]) => row(k, v)).join("") +
        '<p class="hint">The queue model estimates how much volume trades ahead of you. Actual priority, hidden orders and market impact can change whether you fill. Simulated results do not establish a trading advantage.</p>',
    );
    $("testExport").disabled = !tests.length && batch.length !== 30;
  }
  $("runTests").onclick = () => {
    try {
      tests = M.stressCases(cfg).map(([name, c]) =>
        comparison(tape, c, name, scene === "CSV" ? null : seed),
      );
      html(
        "cases",
        table(
          [
            "Assumption",
            policy,
            $("baseline").value,
            "Net difference",
            "Drawdown",
            "Fills",
            "End units",
            "Stop",
          ],
          tests.map((r) => [
            r.label,
            cash(r.candidate),
            cash(r.baseline),
            cash(r.delta),
            money(r.dd),
            num(r.passive),
            num(r.end),
            r.stop || "—",
          ]),
        ) +
          '<p class="hint">The delay test adds two events. Full queue places all displayed size ahead. Combined applies all three changes. Drawdown, fills, end units and stop refer to ' +
          policy +
          ".</p>",
      );
      findings();
    } catch (err) {
      set("cases", err.message);
    }
  };
  $("batch").onclick = async () => {
    const id = ++epoch;
    batch = [];
    $("batch").disabled = true;
    findings();
    const out = [];
    try {
      for (const label of M.scenarios) {
        for (let j = 0; j < 5; j++) {
          const s = 4801 + out.length;
          set("batchOut", "Running session " + (1 + out.length) + " of 30 · " + label);
          await new Promise((resolve) => setTimeout(resolve, 8));
          if (epoch !== id) return;
          out.push(comparison(M.sample(inst, label, s), cfg, label, s));
        }
      }
      batch = out;
      const t = M.pairedStats(batch);
      html(
        "batchOut",
        cards([
          ["Mean net difference", money(t.mean), "Policy minus benchmark", ink(t.mean)],
          ["Higher net P&L", t.wins + " / 30", "Paired sessions"],
          ["Lower bound", money(t.low), "2.5th percentile"],
          ["Upper bound", money(t.high), "97.5th percentile"],
          ["Drawdown change", money(t.draw), "Lower is better", ink(-t.draw)],
        ]) +
          '<div class="overflow">' +
          table(
            [
              "Scenario",
              policy,
              $("baseline").value,
              "Mean difference",
              "Higher net",
              "Drawdown change",
              "Weakest run",
            ],
            M.scenarios.map((name) => {
              const rows = batch.filter((x) => x.label === name),
                s = M.pairedStats(rows);
              const weak = rows.reduce((a, b) => (a.delta < b.delta ? a : b));
              return [
                name,
                money(M.mean(rows.map((r) => r.candidate))),
                money(M.mean(rows.map((r) => r.baseline))),
                cash(s.mean),
                s.wins + " / 5",
                color(money(s.draw), -s.draw),
                '<button class="link" data-seed="' + weak.seed + '">Replay ' + weak.seed + " ↗</button>",
              ];
            }),
          ) +
          '</div><p class="hint">Each row averages five paired runs. Bounds describe the middle 95% of 1,000 resampled means across all 30 simulated sessions. They describe this scenario mix only. Replay opens the lowest net difference in each row and clears any manual stop.</p>',
      );
      all("[data-seed]").forEach(
        (b) =>
          (b.onclick = () => {
            const target = batch.find((v) => v.seed === +b.dataset.seed);
            seed = target.seed;
            $("scenario").value = target.label;
            chart = "pnl";
            mode("chart", chart);
            replay(true, false, true);
            visit("quotes");
            scrollTo(0, 0);
          }),
      );
      findings();
    } catch (err) {
      set("batchOut", err.message);
    } finally {
      if (epoch === id) $("batch").disabled = false;
    }
  };
  $("testExport").onclick = () => save("validation.csv", csv([...tests, ...batch]));
  /* Read-only observations. No quote-only data can enter the trade simulator. */
  const feeds = {
    history: [
      "GMO FX · 1-minute history",
      "Matched bid and ask closes for a Japan trading date. Try 14 May 2026. Times below are UTC.",
    ],
    gmo: [
      "GMO FX · current quote",
      "Public FX snapshot. Watching pauses if the feed becomes stale or the provider closes.",
    ],
    ecb: [
      "ECB · daily reference",
      "Daily currency reference via Frankfurter. It has no bid, ask or executable spread.",
    ],
    demo: [
      "TradeLocker · demo",
      "One demo FX snapshot per request. The provider does not supply a quote timestamp here. Wait at least 10 seconds between requests.",
    ],
    oanda: ["OANDA · practice", "Practice FX bid and ask with displayed liquidity."],
    alpaca: ["Alpaca · IEX", "IEX quotes for US stocks and funds. This feed covers a single venue."],
  };
  const flags = { demo: "--tradelocker-demo", oanda: "--oanda-practice", alpaca: "--alpaca-iex" };
  const bridge =
    location.protocol === "http:" && location.hostname === "127.0.0.1" && location.hash.length > 20;
  let availability = { ecb: Object.keys(MARKETS).filter((k) => MARKETS[k].group.includes("FX")) },
    connected = false,
    observations = [],
    info = null,
    view = "spread",
    token = 0,
    wantWatch = false,
    watchTimer,
    waiting = false,
    sourceError = "",
    lastQuote = null,
    ageTimer;
  const provider = () => $("provider").value;
  function validSource(p) {
    return !(bridge && !connected) && !!availability[p]?.includes(sym);
  }
  function chooseStatus(p) {
    if (validSource(p)) return p === "ecb" && !connected ? "On demand" : "Available";
    const fx = inst.group.includes("FX"),
      equity = ["Stock", "ETF"].includes(inst.group);
    if ((p === "alpaca" ? !equity : !fx) || (["gmo", "history"].includes(p) && sym === "USD/CAD"))
      return "Unsupported";
    if (!connected) return "Full package";
    if (!availability[p]?.length) return "Off";
    return "Unavailable";
  }
  async function readJSON(url) {
    const resp = await fetch(url, {
      headers: { "X-Desk-Key": location.hash.slice(1) },
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(25000),
    });
    const body = await resp.json();
    if (!resp.ok) throw Error(body.error || "Price data unavailable.");
    return body;
  }
  function sources(auto = false) {
    const keys = Object.keys(feeds);
    if (auto || !validSource(provider())) {
      $("provider").value =
        keys.find(validSource) ||
        (inst.group.includes("FX") ? "history" : inst.group === "Futures" ? "history" : "alpaca");
    }
    set("connection", connected ? "LOCAL BRIDGE  /  READY" : "STANDALONE  /  ON DEVICE");
    html(
      "providerList",
      keys
        .map((k) => {
          const state = chooseStatus(k),
            hint = flags[k]
              ? "Start locally with python3 app.py " + flags[k]
              : k === "ecb"
                ? "Six currency pairs · No account needed"
                : "Public FX · Open Start_Maker.command";
          return row(
            "<strong>" + feeds[k][0] + "</strong><br>" + hint,
            validSource(k) ? '<span class="good">' + state + "</span>" : state,
          );
        })
        .join(""),
    );
    selectFeed();
  }
  function endWatch() {
    if (!waiting) $("fetch").disabled = !validSource(provider());
    clearTimeout(watchTimer);
    wantWatch = false;
    set("watch", "Watch every 5s");
  }
  function clearFeed() {
    token++;
    endWatch();
    waiting = false;
    clearInterval(ageTimer);
    lastQuote = null;
    observations = [];
    info = null;
    show("feedResult", false);
    $("feedExport").disabled = true;
    set("feedMsg", "");
    $("feedMsg").className = "";
    $("fetch").disabled = !validSource(provider());
    $("watch").disabled = $("fetch").disabled;
  }
  function selectFeed() {
    clearFeed();
    const p = provider(),
      state = chooseStatus(p);
    show("dateLabel", p === "history");
    show("watch", ["gmo", "oanda", "alpaca"].includes(p));
    set("fetch", p === "history" ? "Load session" : p === "ecb" ? "Get reference" : "Get quote");
    let hint = feeds[p][1];
    if (state === "Full package") hint += " Open Start_Maker.command in the ZIP first.";
    if (state === "Off") hint += " Start the local app with " + flags[p] + " to enable it.";
    if (state === "Unavailable") hint += " This symbol was not found on your demo server.";
    if (state === "Unsupported")
      hint =
        inst.group === "Futures"
          ? "Exchange futures are available in replay only. Select GLD or USO to observe a related US fund via Alpaca."
          : "This source does not cover " + sym + ". Choose another source or instrument.";
    if (!connected && p === "ecb" && validSource(p))
      hint += " Open Start_Maker.command from the ZIP for intraday bid and ask data.";
    set("sourceHelp", hint + (sourceError ? " " + sourceError : ""));
  }
  function message(s, state = "") {
    set("feedMsg", s);
    $("feedMsg").className = state;
  }
  function updateAge() {
    if (!lastQuote) return;
    const q = lastQuote,
      age = Math.max(0, (Date.now() - q.ms) / 1000);
    const state = age > 15 && ["OBSERVED", "OPEN"].includes(q.state) ? "STALE" : q.state;
    const ready = ["OBSERVED", "OPEN"].includes(state);
    message(
      state +
        "  ·  " +
        (q.sourceTimed ? "Source time " : "Received locally ") +
        dateTime(q.ms) +
        (q.sourceTimed ? "  ·  Age " + num(age) + " s" : "  ·  Source time unavailable"),
      ready ? "good" : "warn",
    );
    if (!ready) endWatch();
  }
  function feedDraw() {
    if (page !== "data" || !info) return;
    const rows = info.out,
      spread = view === "spread",
      model = view === "model";
    set(
      "feedTitle",
      spread ? "Market spread · ticks" : model ? "Model quotes · " + sym : "Observed prices · " + sym,
    );
    plot(
      true,
      spread
        ? [["Bid–ask spread", blue, (i) => rows[i].spread]]
        : model
          ? [
              ["Indicative bid", mint, (i) => rows[i].bid],
              ["Indicative ask", rose, (i) => rows[i].ask],
              ["Market midpoint", ice, (i) => rows[i].mid],
            ]
          : [
              ["Market bid", mint, (i) => observations[i].bid],
              ["Market ask", rose, (i) => observations[i].ask],
            ],
      0,
      rows.length - 1,
      spread ? (v) => num(v, 1) : (v) => px(v, model ? 1 : 0),
      (i) => rows[i].ms,
      [],
      false,
    );
  }
  function feedDisplay() {
    const past = provider() === "history";
    info = M.observe(observations, inst, cfg, past ? 60000 : 0);
    const q = observations.at(-1),
      current = info.out.at(-1);
    metrics("feedCards", [
      ["Last bid", px(q.bid), past ? "One-minute close" : "Provider price", "good"],
      ["Last ask", px(q.ask), past ? "One-minute close" : "Provider price", "bad"],
      ["Last spread", num(current.spread, 1), "Ticks"],
      ["Median spread", num(info.median, 1), "Ticks"],
      ["95th percentile", num(info.p95, 1), "Spread in ticks"],
    ]);
    set(
      "feedFoot",
      num(observations.length) +
        " observations · " +
        num(info.gaps) +
        " gaps · " +
        dateTime(observations[0].ms) +
        " to " +
        dateTime(q.ms) +
        ". " +
        (past ? "These are minute closes. " : "These are snapshots. ") +
        "Neither trade direction nor queue position is observed.",
    );
    const { above, below, compared } = info,
      miss = above + below;
    const last = info.out.findLast((x) => x.bid !== null);
    const detail = compared
      ? "<p>In <strong>" +
        num(miss) +
        " of " +
        num(compared) +
        "</strong> eligible pairs of observations (" +
        pct(miss / compared) +
        "), the next midpoint moved beyond the earlier model bid or ask.</p>"
      : "<p>No eligible price comparisons yet. The model needs four consecutive timestamped observations to warm up and a fifth to check a quote. Closed or unverified prices are excluded.</p>";
    html(
      "shadowText",
      detail +
        row("Above ask / below bid", num(above) + " / " + num(below)) +
        row("Latest observation", current.state) +
        (last
          ? row(
              "Last model bid / ask · " + clock(last.ms).slice(0, 8) + " UTC",
              px(last.bid) + " / " + px(last.ask),
            )
          : "") +
        '<p class="hint">Model uses the observed spread, depth when available, fees and recent volatility. A spread above ' +
        num(cfg.wide, 1) +
        " ticks blocks a new quote. Time gaps, closed markets and unknown source times cannot count as outcomes. This measures subsequent price movement only.</p>",
    );
    show("feedResult", true);
    $("feedExport").disabled = false;
    feedDraw();
  }
  async function loadFeed() {
    const p = provider(),
      id = token;
    if (!validSource(p) || waiting) return;
    waiting = true;
    $("fetch").disabled = true;
    message("Requesting " + feeds[p][0] + "…");
    clearInterval(ageTimer);
    try {
      let value;
      if (connected)
        value = await readJSON(
          "/read?" + new URLSearchParams({ source: p, symbol: sym, day: $("date").value }),
        );
      else if (p === "ecb") {
        const resp = await fetch("https://api.frankfurter.dev/v2/rate/" + sym + "?providers=ECB", {
          credentials: "omit",
          referrerPolicy: "no-referrer",
          redirect: "error",
          signal: AbortSignal.timeout(12000),
        });
        const body = await resp.json();
        if (
          !resp.ok ||
          body.base + "/" + body.quote !== sym ||
          !Number.isFinite(body.rate) ||
          body.rate <= 0 ||
          !/^\d{4}-\d\d-\d\d$/.test(body.date)
        )
          throw Error("Reference unavailable.");
        value = { day: body.date, rate: body.rate };
      } else throw Error("Use the local launcher for this connection.");
      if (id !== token) return;
      if (p === "ecb") {
        message(
          sym +
            "   ·   " +
            px(value.rate) +
            "   ·   ECB reference for " +
            value.day +
            "   ·   Daily rate only",
          "note",
        );
        return;
      }
      if (p === "history") {
        observations = value.points;
        message(
          "Session " +
            value.date +
            "   ·   " +
            num(value.points.length) +
            " paired minutes   ·   " +
            value.skipped +
            " unmatched or invalid observations skipped",
          "note",
        );
      } else {
        if (observations.length && value.ms < observations.at(-1).ms)
          throw Error("Source time moved backwards. Watch stopped.");
        if (!observations.length || value.ms > observations.at(-1).ms) observations.push(value);
        else observations[observations.length - 1] = value;
        if (observations.length > 2000) observations.shift();
        lastQuote = value;
        updateAge();
        ageTimer = setInterval(updateAge, 1000);
      }
      feedDisplay();
    } catch (e) {
      if (id !== token) return;
      endWatch();
      message(
        (e.name === "TypeError"
          ? "Could not reach the data source. Check the connection or reopen the local launcher."
          : e.message) + (info ? " Previous observations remain visible." : ""),
        "warn",
      );
    } finally {
      if (id === token) {
        waiting = false;
        $("fetch").disabled = wantWatch;
        if (wantWatch) watchTimer = setTimeout(loadFeed, 5000);
      }
    }
  }
  $("fetch").onclick = loadFeed;
  $("watch").onclick = () => {
    if (wantWatch) {
      endWatch();
      $("fetch").disabled = waiting;
      return;
    }
    wantWatch = true;
    set("watch", "Stop watching");
    loadFeed();
  };
  drop("provider", selectFeed);
  drop("date", selectFeed);
  all("[data-view]").forEach(
    (b) =>
      (b.onclick = () => {
        view = b.dataset.view;
        mode("view", view);
        feedDraw();
      }),
  );
  $("feedExport").onclick = () =>
    save(
      provider() + "_observations.csv",
      csv(
        observations.map((q, i) => ({
          source: provider(),
          symbol: sym,
          timeUTC: new Date(q.ms).toISOString(),
          clock: q.sourceTimed === false ? "receipt" : "source",
          bid: q.bid,
          ask: q.ask,
          spreadTicks: +info.out[i].spread.toFixed(6),
          status: q.state || "minute close",
          modelBid: info.out[i].bid,
          modelAsk: info.out[i].ask,
          nextMid: info.out[i].next,
        })),
      ),
    );
  $("provider").replaceChildren(...Object.entries(feeds).map(([v, [title]]) => new Option(title, v)));
  if ("ResizeObserver" in window) {
    const watchSize = new ResizeObserver(() => {
      if (page === "quotes" && selected) draw();
    });
    watchSize.observe($("chart").parentNode);
  }
  options("symbol", Object.keys(MARKETS));
  options("policy", M.policies);
  changeSymbol();
  if (bridge)
    readJSON("/sources")
      .then((value) => {
        availability = value;
        connected = true;
        sources(true);
      })
      .catch(() => {
        sourceError = "Local connection unavailable. Reopen the launcher.";
        sources(true);
      });
})();
