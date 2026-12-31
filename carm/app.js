(function () {
  const $ = (id) => document.getElementById(id);
  const tip = $("tooltip");
  const SHORT = {
    Credit: "Credit",
    "Equity volatility": "Equity vol",
    "Dispersion and correlation": "Dispersion",
    "Rates and macro": "Rates",
    "Factor and breadth": "Factor",
    "Cross-asset": "Cross-asset",
  };

  function fmt(x, n) {
    if (x === null || x === undefined || Number.isNaN(x)) return "—";
    return Number(x).toFixed(n == null ? 2 : n);
  }
  function sgn(x, n) {
    if (x === null || x === undefined || Number.isNaN(x)) return "—";
    const v = Number(x);
    return (v > 0 ? "+" : "") + v.toFixed(n == null ? 2 : n);
  }
  function clsNum(x) {
    if (x === null || x === undefined) return "";
    return Number(x) > 0 ? "pos" : Number(x) < 0 ? "neg" : "";
  }
  function showTip(ev, html) {
    tip.hidden = false;
    tip.innerHTML = html;
    tip.style.left = Math.min(ev.clientX + 12, window.innerWidth - 220) + "px";
    tip.style.top = ev.clientY + 12 + "px";
  }
  function hideTip() { tip.hidden = true; }

  function fitCanvas(canvas) {
    const dpr = window.devicePixelRatio || 1;
    const cssW = canvas.clientWidth || canvas.parentElement.clientWidth || 640;
    if (!canvas.dataset.h) canvas.dataset.h = canvas.getAttribute("height") || "240";
    const cssH = Number(canvas.dataset.h) || 240;
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    canvas.style.height = cssH + "px";
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w: cssW, h: cssH };
  }

  function regimeColor(r) {
    if (r === "Risk-on") return "rgba(47,125,74,0.16)";
    if (r === "Risk-off") return "rgba(178,58,58,0.16)";
    if (r === "Mixed") return "rgba(181,129,26,0.14)";
    return "transparent";
  }

  function drawLineChart(canvas, opts) {
    const { ctx, w, h } = fitCanvas(canvas);
    const pad = { l: 46, r: opts.right ? 48 : 12, t: 12, b: 24 };
    const xs = opts.dates;
    const n = xs.length;
    ctx.clearRect(0, 0, w, h);
    if (!n) return;
    const plotW = w - pad.l - pad.r;
    const plotH = h - pad.t - pad.b;
    const xAt = (i) => pad.l + (n === 1 ? plotW / 2 : (i / (n - 1)) * plotW);

    if (opts.regimes) {
      for (let i = 0; i < n; i++) {
        const x0 = i === 0 ? pad.l : (xAt(i - 1) + xAt(i)) / 2;
        const x1 = i === n - 1 ? pad.l + plotW : (xAt(i) + xAt(i + 1)) / 2;
        ctx.fillStyle = regimeColor(opts.regimes[i]);
        ctx.fillRect(x0, pad.t, Math.max(1, x1 - x0), plotH);
      }
    }

    function scale(vals) {
      const nums = vals.filter((v) => v !== null && v !== undefined && !Number.isNaN(v));
      let min = Math.min.apply(null, nums);
      let max = Math.max.apply(null, nums);
      if (min === max) { min -= 1; max += 1; }
      const padY = (max - min) * 0.08;
      return { min: min - padY, max: max + padY };
    }
    const left = scale(opts.left);
    const right = opts.right ? scale(opts.right) : null;
    const yL = (v) => pad.t + (1 - (v - left.min) / (left.max - left.min)) * plotH;
    const yR = (v) => pad.t + (1 - (v - right.min) / (right.max - right.min)) * plotH;

    ctx.strokeStyle = "#e6dfd2";
    ctx.lineWidth = 1;
    ctx.fillStyle = "#5d6772";
    ctx.font = "11px ui-sans-serif, system-ui, sans-serif";
    for (let g = 0; g < 4; g++) {
      const y = pad.t + (g / 3) * plotH;
      ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(pad.l + plotW, y); ctx.stroke();
      const lv = left.max - (g / 3) * (left.max - left.min);
      ctx.fillText(lv.toFixed(opts.leftDigits || 0), 4, y + 3);
      if (right) {
        const rv = right.max - (g / 3) * (right.max - right.min);
        ctx.fillText(rv.toFixed(0), w - pad.r + 6, y + 3);
      }
    }

    function stroke(vals, yfn, color, width) {
      ctx.beginPath();
      let started = false;
      for (let i = 0; i < n; i++) {
        const v = vals[i];
        if (v === null || v === undefined || Number.isNaN(v)) { started = false; continue; }
        const x = xAt(i), y = yfn(v);
        if (!started) { ctx.moveTo(x, y); started = true; }
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = color;
      ctx.lineWidth = width || 1.6;
      ctx.stroke();
    }
    if (opts.ma) stroke(opts.ma, yL, "#8aa0b8", 1.2);
    stroke(opts.left, yL, opts.leftColor || "#1f4e79", 1.8);
    if (opts.right) stroke(opts.right, yR, opts.rightColor || "#8a5a2b", 1.5);

    if (opts.markers) {
      opts.markers.forEach((m) => {
        const i = xs.indexOf(m);
        if (i < 0) return;
        const x = xAt(i);
        ctx.fillStyle = "#1f4e79";
        ctx.beginPath();
        ctx.moveTo(x, pad.t + plotH);
        ctx.lineTo(x - 4, pad.t + plotH + 7);
        ctx.lineTo(x + 4, pad.t + plotH + 7);
        ctx.closePath();
        ctx.fill();
      });
    }

    ctx.fillStyle = "#5d6772";
    ctx.fillText(xs[0], pad.l, h - 6);
    ctx.fillText(xs[n - 1], pad.l + plotW - 62, h - 6);

    canvas.onmousemove = function (ev) {
      const rect = canvas.getBoundingClientRect();
      const x = ev.clientX - rect.left;
      let i = Math.round(((x - pad.l) / plotW) * (n - 1));
      i = Math.max(0, Math.min(n - 1, i));
      const bits = [xs[i], opts.leftName + " " + fmt(opts.left[i], 2)];
      if (opts.ma) bits.push("50d " + fmt(opts.ma[i], 2));
      if (opts.right) bits.push(opts.rightName + " " + fmt(opts.right[i], 2));
      if (opts.regimes && opts.regimes[i]) bits.push(opts.regimes[i]);
      showTip(ev, bits.join("<br>"));
    };
    canvas.onmouseleave = hideTip;
  }

  function drawSpark(canvas, vals, up) {
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth || 160;
    const h = 42;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const nums = vals.filter((v) => v !== null && v !== undefined);
    if (nums.length < 2) return;
    const min = Math.min.apply(null, nums);
    const max = Math.max.apply(null, nums);
    const span = max - min || 1;
    ctx.beginPath();
    vals.forEach((v, i) => {
      if (v === null || v === undefined) return;
      const x = (i / (vals.length - 1)) * w;
      const y = 4 + (1 - (v - min) / span) * (h - 8);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = up ? "#2f7d4a" : "#b23a3a";
    ctx.lineWidth = 1.4;
    ctx.stroke();
  }

  var HEAT_COLORS = ["#2f7d4a", "#6ba87d", "#b7d7c2", "#ead7a4", "#e3a39b", "#cf5a55", "#a61c24"];

  function heatColor(n) {
    const i = Math.max(0, Math.min(6, n || 0));
    return HEAT_COLORS[i];
  }

  function renderHeatRow(label, weak, drop4, metaL, metaR) {
    const cells = weak.map((n, i) => {
      const mark = drop4 && drop4.indexOf(i) >= 0 ? ' class="drop4"' : "";
      return "<span" + mark + ' title="Day ' + (i + 1) + ": " + n + ' weak" style="background:' + heatColor(n) + '"></span>';
    }).join("");
    return '<div class="heat-row"><div>' + label + '</div><div class="heat-cells">' + cells +
      '</div><div class="heat-meta">' + metaL + '</div><div class="heat-meta">' + metaR + "</div></div>";
  }

  function kpi(lbl, val, sub) {
    return '<div class="kpi"><span class="lbl">' + lbl + '</span><span class="val">' + val +
      '</span><span class="sub">' + (sub || "") + "</span></div>";
  }

  function render(d) {
    const mode = d.run_mode === "intraday" ? "intraday" : "close";
    $("mode-badge").textContent = d.run_mode_label || (mode === "intraday" ? "Intraday Snapshot (Noon ET)" : "Official Close");
    $("mode-badge").className = "badge" + (mode === "intraday" ? " intraday" : "");
    $("data-date").textContent = "Market data date " + d.data_as_of;
    $("updated-at").textContent = "Updated " + (d.updated_at_et || d.generated_at);
    $("coverage").textContent = "Coverage " + d.coverage.computed + "/" + d.coverage.of;
    const pcs = d.prior_close_series || [];
    if (pcs.length) {
      $("prior-close-note").hidden = false;
      $("prior-close-note").textContent = "Intraday honesty: these series still use the prior official close because today's bar was not available: " +
        pcs.map((x) => x.series + " (" + x.prior_close_date + ")").join(", ") + ".";
    }

    const r = d.regime, a = d.rai, c = d.composite;
    $("kpis").innerHTML = [
      kpi("Regime", r.label, r.rai_vs_50d + " 50d · " + r.rai_20d + " 20d · improving " + fmt(r.improving_share_pillar_equal_pct, 1) + "%"),
      kpi("RAI", fmt(a.level), sgn(a.diff_vs_50d) + " vs 50d · 20d " + sgn(a.chg20)),
      kpi("Composite", sgn(c.score), "pillar-equal average"),
      kpi("Flashing / Watch", c.flashing + " / " + c.watch, "of " + d.coverage.computed + " computed"),
      kpi("Pillar-weighted flashing", fmt(c.pillar_weighted_flashing_pct, 1) + "%", "each pillar counts equally"),
      kpi("Contagion", fmt(d.contagion.avg_pairwise_corr_60d, 3), fmt(d.contagion.percentile_since_2014, 1) + "th percentile since 2014"),
      kpi("Cross-pillar corr", fmt(d.cross_pillar_corr_60d, 3), "60-day pillar moves"),
      kpi("Strongest − weakest", fmt(d.strongest_minus_weakest_pillar_score), "pillar scores"),
    ].join("");

    $("pillar-grid").innerHTML = d.pillars.map((p, idx) => {
      const up = p.direction20 === "Improving";
      return '<article class="pillar"><header><h4>' + (SHORT[p.pillar] || p.pillar) +
        '</h4><span class="dir ' + (up ? "up" : "down") + '">' + p.direction20 +
        '</span></header><div class="chg ' + clsNum(p.chg20) + '">' + sgn(p.chg20) +
        '</div><div class="mini">Score ' + sgn(p.score) + " · prior 20d " + sgn(p.prior20) +
        " · last 5d " + sgn(p.last5) + "<br>" + p.state + " · improving " + p.improving + "/" + p.total +
        '</div><canvas data-spark="' + idx + '"></canvas></article>';
    }).join("");
    d.pillars.forEach((p, idx) => {
      const cv = document.querySelector('canvas[data-spark="' + idx + '"]');
      drawSpark(cv, p.spark || [], p.direction20 === "Improving");
    });

    const stats = d.regime_stats_own || {};
    $("regime-stats").textContent = ["Risk-on", "Mixed", "Risk-off"].map((k) => {
      const s = stats[k] || {};
      return k + " " + fmt(s.share_of_days_pct, 1) + "% of days, S&P higher 13w later " + fmt(s.spx_higher_13w_later_pct, 1) + "%";
    }).join(" · ") + ". Computed on this rebuild since 2014; the regime label alone is not treated as an edge.";

    $("regime-cards").innerHTML = [
      '<article class="regime-card on"><h3>Risk-on</h3><p>RAI above its 50-day average, rising over 20 days, and 55% or more of indicators improving (pillar-equal share).</p></article>',
      '<article class="regime-card mix"><h3>Mixed</h3><p>Signals disagree. Risk appetite is changing hands.</p></article>',
      '<article class="regime-card off"><h3>Risk-off</h3><p>RAI below its 50-day average, falling over 20 days, and 45% or fewer improving. Where fear, and the V, live.</p></article>',
    ].join("");

    function paintRai(range) {
      const h = range === "weekly" ? d.history_weekly : range === "3m" ? d.history_3m : d.history_2y;
      drawLineChart($("rai-chart"), {
        dates: h.dates, left: h.rai, ma: h.rai_ma50, regimes: h.regime,
        leftName: "RAI", leftDigits: 0,
      });
      drawLineChart($("share-chart"), {
        dates: h.dates, left: h.improving_share, leftName: "Improving %", leftDigits: 0, leftColor: "#1f4e79",
      });
    }
    paintRai("weekly");
    $("rai-range").onclick = function (ev) {
      const btn = ev.target.closest("button");
      if (!btn) return;
      [...$("rai-range").querySelectorAll("button")].forEach((b) => b.classList.toggle("on", b === btn));
      paintRai(btn.dataset.range);
    };

    const wl = d.who_leads || {};
    $("who-copy").textContent = "Who leads: the index or the S&P? Comparing the Risk Appetite Index with the S&P 500. Correlation of 20-day changes since 2020: " +
      fmt(wl.corr_same_day_20d_changes_since_2020, 2) + ". RAI 20-day change vs the next 20-day S&P move: " +
      fmt(wl.corr_rai20_vs_spx_next20_since_2020, 2) + ". At confirmed 8%+ bottoms since 2020, the RAI low came a median " +
      fmt(wl.median_rai_lead_days, 1) + " trading days before the S&P low. [DEFAULT] bottoms: 8% below the prior 126-day high and lowest close within ±20 days.";

    function paintLead(range) {
      const h = range === "2y" ? d.history_2y : d.history_2020;
      const marks = (wl.bottoms_8pct_since_2020 || []).map((x) => x.spx_low);
      drawLineChart($("lead-chart"), {
        dates: h.dates, left: h.rai, right: h.spx, markers: marks,
        leftName: "RAI", rightName: "S&P", leftDigits: 0,
      });
      drawLineChart($("lead-share"), {
        dates: h.dates, left: h.improving_count, leftName: "Improving count", leftDigits: 0, leftColor: "#b23a3a",
      });
    }
    paintLead("2020");
    $("lead-range").onclick = function (ev) {
      const btn = ev.target.closest("button");
      if (!btn) return;
      [...$("lead-range").querySelectorAll("button")].forEach((b) => b.classList.toggle("on", b === btn));
      paintLead(btn.dataset.range);
    };
    $("lead-stats").innerHTML = [
      '<div class="pill">Same-day 20d correlation ' + fmt(wl.corr_same_day_20d_changes_since_2020, 2) + "</div>",
      '<div class="pill">RAI 20d vs next S&P 20d ' + fmt(wl.corr_rai20_vs_spx_next20_since_2020, 2) + "</div>",
      '<div class="pill">Median RAI lead at 8% lows ' + fmt(wl.median_rai_lead_days, 1) + " days</div>",
      '<div class="pill">' + ((wl.bottoms_8pct_since_2020 || []).length) + " confirmed 8%+ lows since 2020</div>",
    ].join("");

    const wash = (d.heat || []).filter((x) => x.group === "Washout");
    const drop = (d.heat || []).filter((x) => x.group !== "Washout");
    function heatGroup(title, rows) {
      return '<div class="heat-block"><h3>' + title + "</h3>" + rows.map((r) =>
        renderHeatRow(r.low, r.weak, r.drop4, r.days_5plus_weak + " of 40",
          (r.spx_3m_later_pct == null ? "—" : sgn(r.spx_3m_later_pct, 1) + "%"))
      ).join("") + "</div>";
    }
    $("heat").innerHTML = heatGroup("Washouts: 5 or 6 pillars weak on at least 20 of the prior 40 days", wash) +
      heatGroup("Price drops: the other 9%+ lows", drop) +
      '<p class="copy">Each strip is 40 trading days ending at the low. Green = fewer weak pillars; red = more weak pillars. Marked cells are a 4% three-day S&amp;P drop. Right-hand figures: days with 5+ pillars weak, then the S&amp;P return 3 months later.</p>';
    $("current-window-label").textContent = "from " + d.current_window_start;
    $("current-heat").innerHTML = renderHeatRow("Now", d.current_window || [], [],
      (d.signals.washout.days_with_5plus_weak_last40 || 0) + " of 40",
      (d.signals.washout.pillars_weak_today || 0) + " weak today");

    const pillars = [...new Set(d.indicators.map((x) => x.pillar))];
    $("filter-pillar").innerHTML = '<option value="">All pillars</option>' + pillars.map((p) => "<option>" + p + "</option>").join("");
    function paintTable() {
      const pf = $("filter-pillar").value;
      const ff = $("filter-flag").value;
      $("ind-body").innerHTML = d.indicators.filter((x) => {
        const flag = x.flag || "Normal";
        return (!pf || x.pillar === pf) && (!ff || flag === ff);
      }).map((x) => {
        const flag = x.flag || "Normal";
        return "<tr><td>" + x.id + "</td><td>" + x.name + "</td><td>" + x.pillar + "</td><td class='" + clsNum(x.score) + "'>" +
          sgn(x.score) + "</td><td class='flag-" + flag + "'>" + flag + "</td><td>" +
          (x.improving20 == null ? "—" : x.improving20 ? "Improving" : "Deteriorating") + "</td><td>" +
          (x.improving15 == null ? "—" : x.improving15 ? "Improving" : "Deteriorating") + "</td><td>" +
          fmt(x.value, 4) + "</td></tr>";
      }).join("");
    }
    paintTable();
    $("filter-pillar").onchange = paintTable;
    $("filter-flag").onchange = paintTable;

    const g = d.signals;
    const f = g.four_step || {};
    const o = g.oversold_reset || {};
    const e = g.early_warning || {};
    const b = g.bitcoin_overlay || {};
    const pr = g.red_arrow_projection || {};
    const fourBits = f.trigger ? [
      "Trigger " + f.trigger,
      "RSI&lt;30: " + (f.steps && f.steps["2_rsi_below_30"] ? "met" : "not met") + " (min " + fmt(f.rsi_min_in_window, 1) + ")",
      "Capitulation: " + (f.steps && f.steps["3_capitulation"] ? f.capitulation_day + " (" + sgn(f.capitulation_3d_pct) + "%)" : "not met"),
      "Thrust: " + (f.steps && f.steps["4_thrust"] ? f.thrust_day + " (" + sgn(f.thrust_3d_pct) + "%)" : "not met"),
    ] : ["No extended-panic trigger on record"];
    $("signal-grid").innerHTML = [
      '<article class="signal"><h3>Extended panic · 32 of 40</h3><p>Risk-off days in the last 40: <strong>' + g.risk_off_days_last40 +
        '</strong> (trigger at 32). Condition met today: ' + (g.trigger_condition_today ? "yes" : "no") +
        ". Latest episode start: " + (g.latest_trigger || "none") + ".</p><p>Episodes marked since 2014: " +
        (g.extended_panic_episodes || []).join(", ") + ".</p></article>",
      '<article class="signal"><h3>Red arrow · 15-day credit + cross-asset</h3><p>Improving now: ' + g.cc_improving_15d + "/" +
        g.cc_improving_15d_available + " on 15 days, " + g.cc_improving_20d + "/" + g.cc_improving_20d_available +
        " on 20 days. Red arrow needs 5 of 9 for 2 days after a trigger.</p><p>Confirmed: " + (g.red_arrow_date || "not yet") +
        ". Flat-price projection: " + (pr.date || pr.status || "none") + ".</p><p>Stress run below 5 of 9: " +
        g.cc_stress_run_days_below5 + " day(s). Sub-index 20d change " + sgn(g.cc_subindex_20d_change) +
        " (" + fmt(g.cc_subindex_20d_percentile, 1) + "th percentile).</p></article>",
      '<article class="signal"><h3>Four-step</h3><ul>' + fourBits.map((x) => "<li>" + x + "</li>").join("") +
        "</ul><p>S&amp;P RSI14 " + fmt(g.spx_rsi14, 1) + ", 3-day change " + sgn(g.spx_3d_change_pct) + "%.</p></article>",
      '<article class="signal"><h3>Oversold reset</h3><p>10-day average improving ' + fmt(o.avg10, 1) + " of " + o.available +
        "; today " + o.improving_count_today + ". RSI filter " + (o.rsi_filter_met ? "met" : "not met") +
        " (min prior 20d " + fmt(o.rsi_min_prior20, 1) + "). Armed at raw 12/20: " + (o.armed_raw_thresholds ? "yes" : "no") +
        ". Scaled [DEFAULT] " + fmt(o.scaled_low_thr, 2) + "/" + fmt(o.scaled_high_thr, 2) + ": " +
        (o.armed_scaled_thresholds ? "armed" : "not armed") + ".</p></article>",
      '<article class="signal"><h3>Reduce-risk</h3><p>Risk-on share of the last 40 days: ' + fmt(g.reduce_risk.risk_on_share_last40_pct, 1) +
        "%. S&amp;P RSI14 " + fmt(g.reduce_risk.spx_rsi14, 1) +
        ". The video’s stretch thresholds (80% Risk-on with RSI 70+) are context, not a trade instruction.</p></article>",
      '<article class="signal"><h3>Early warning</h3><p>Lead-six deteriorating: ' + e.lead_six_deteriorating +
        "/6. Warning flag " + (e.warning_flag ? "on" : "off") + " (" +
        (e.vix_deteriorating == null ? "VIX data missing" : "VIX " + (e.vix_deteriorating ? "deteriorating" : "not")) +
        ", TIP/IEF " + (e.tip_ief_deteriorating ? "deteriorating" : "not") + ", SMH/SPY " +
        (e.smh_spy_deteriorating ? "deteriorating" : "not") + "). S&amp;P distance from 252-day high " +
        sgn(e.spx_dist_from_252d_high_pct) + "%.</p></article>",
      '<article class="signal"><h3>Bitcoin CARM overlay</h3><p>Risk-off days in the last 20: <strong>' + b.risk_off_days_last20 +
        "</strong> (exit-count threshold 12). " + (b.btc_close_source || "BTC") + " is " +
        (b.btc_below_20d_avg == null ? "n/a versus" : (b.btc_below_20d_avg ? "below" : "above")) +
        " its 20-day average (" + fmt(b.btc_close, 1) + " vs " + fmt(b.btc_20d_avg, 1) +
        "). Fast, slow, and combined Bitcoin rebuilds are in the Bitcoin models section.</p></article>",
      '<article class="signal"><h3>Washout context</h3><p>' + g.washout.pillars_weak_today +
        " of 6 pillars weak today; " + g.washout.days_with_5plus_weak_last40 +
        " of the last 40 days had 5+ pillars weak. Weak today: " +
        ((g.washout.weak_pillars_today || []).join(", ") || "none") + ".</p></article>",
    ].join("");

    renderBitcoinModels(d);

    const hy = d.hygiene || {};
    $("defaults-body").innerHTML =
      "<h3>What changed</h3><p>" + (d.changes_since_last_report || []).join(" ") + "</p>" +
      "<h3>Defaults used</h3><ul>" + (d.defaults || []).map((x) => "<li>" + x + "</li>").join("") + "</ul>" +
      "<h3>Sources</h3><p>" + Object.keys(d.sources || {}).map((k) => k + ": " + d.sources[k]).join("; ") + "</p>" +
      "<h3>Caveats</h3><p>" + (hy.fred_cross_check || "") + "</p><ul>" +
      (hy.alignment || []).map((x) => "<li>" + x + "</li>").join("") +
      (hy.gaps || []).map((x) => "<li>Gap: " + x.series + " missing " + x.missing_trading_days_after_start + " day(s)</li>").join("") +
      (pcs.map((x) => "<li>Prior close: " + x.series + " from " + x.prior_close_date + " — " + x.reason + "</li>").join("")) +
      ((hy.yahoo_close_pending_cboe || []).map((x) => "<li>" + x.series + ": " + x.reason + "</li>").join("")) +
      "</ul><p>Missing series are left out. Values are never invented.</p>";
  }

  function yn(v) { return v ? "On" : "Off"; }
  function pct(x) { return x == null ? "—" : fmt(x, 1) + "%"; }
  function signedPct(x) { return x == null ? "—" : sgn(x, 1) + "%"; }

  function drawLogPriceChart(canvas, opts) {
    const { ctx, w, h } = fitCanvas(canvas);
    const pad = { l: 52, r: opts.right ? 52 : 12, t: 12, b: 36 };
    const xs = opts.dates || [];
    const n = xs.length;
    ctx.clearRect(0, 0, w, h);
    if (!n) return;
    const plotW = w - pad.l - pad.r;
    const plotH = h - pad.t - pad.b;
    const xAt = (i) => pad.l + (n === 1 ? plotW / 2 : (i / (n - 1)) * plotW);
    function logs(vals) {
      return (vals || []).map((v) => (v == null || v <= 0 ? null : Math.log(v)));
    }
    function scale(vals) {
      const nums = vals.filter((v) => v !== null && v !== undefined && !Number.isNaN(v));
      let min = Math.min.apply(null, nums);
      let max = Math.max.apply(null, nums);
      if (!nums.length) return { min: 0, max: 1 };
      if (min === max) { min -= 1; max += 1; }
      const padY = (max - min) * 0.08;
      return { min: min - padY, max: max + padY };
    }
    const leftVals = opts.logLeft === false ? opts.left : logs(opts.left);
    const rightVals = opts.right ? (opts.logRight === false ? opts.right : logs(opts.right)) : null;
    const left = scale(leftVals);
    const right = rightVals ? scale(rightVals) : null;
    const yL = (v) => pad.t + (1 - (v - left.min) / (left.max - left.min)) * plotH;
    const yR = (v) => pad.t + (1 - (v - right.min) / (right.max - right.min)) * plotH;
    ctx.strokeStyle = "#e6dfd2";
    ctx.fillStyle = "#5d6772";
    ctx.font = "11px ui-sans-serif, system-ui, sans-serif";
    ctx.lineWidth = 1;
    for (let g = 0; g < 4; g++) {
      const y = pad.t + (g / 3) * plotH;
      ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(pad.l + plotW, y); ctx.stroke();
      const lv = Math.exp(left.max - (g / 3) * (left.max - left.min));
      ctx.fillText(opts.logLeft === false ? (left.max - (g / 3) * (left.max - left.min)).toFixed(0) : (lv >= 1000 ? lv.toFixed(0) : lv.toFixed(1)), 4, y + 3);
    }
    function stroke(vals, yfn, color, width) {
      ctx.beginPath();
      let started = false;
      for (let i = 0; i < n; i++) {
        const v = vals[i];
        if (v === null || v === undefined || Number.isNaN(v)) { started = false; continue; }
        const x = xAt(i), y = yfn(v);
        if (!started) { ctx.moveTo(x, y); started = true; }
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = color;
      ctx.lineWidth = width || 1.6;
      ctx.stroke();
    }
    stroke(leftVals, yL, opts.leftColor || "#c47b17", 1.7);
    if (rightVals) stroke(rightVals, yR, opts.rightColor || "#8a5a2b", 1.4);
    (opts.arrows || []).forEach((m) => {
      const i = xs.indexOf(m.date);
      if (i < 0) return;
      const x = xAt(i);
      const y = pad.t + plotH;
      ctx.fillStyle = m.color;
      ctx.beginPath();
      if (m.dir === "up") {
        ctx.moveTo(x, y - 2);
        ctx.lineTo(x - 5, y + 8);
        ctx.lineTo(x + 5, y + 8);
      } else {
        ctx.moveTo(x, y + 8);
        ctx.lineTo(x - 5, y - 2);
        ctx.lineTo(x + 5, y - 2);
      }
      ctx.closePath();
      ctx.fill();
    });
    ctx.fillStyle = "#5d6772";
    ctx.fillText(xs[0], pad.l, h - 6);
    ctx.fillText(xs[n - 1], pad.l + plotW - 62, h - 6);
    canvas.onmousemove = function (ev) {
      const rect = canvas.getBoundingClientRect();
      const x = ev.clientX - rect.left;
      let i = Math.round(((x - pad.l) / plotW) * (n - 1));
      i = Math.max(0, Math.min(n - 1, i));
      const bits = [xs[i]];
      if (opts.left && opts.left[i] != null) bits.push((opts.leftName || "Price") + " " + fmt(opts.left[i], 2));
      if (opts.right && opts.right[i] != null) bits.push((opts.rightName || "Right") + " " + fmt(opts.right[i], 2));
      showTip(ev, bits.join("<br>"));
    };
    canvas.onmouseleave = hideTip;
  }

  function renderBitcoinModels(d) {
    const bm = d.bitcoin_models;
    const panel = $("bitcoin-models");
    if (!bm || bm.error) {
      $("btc-intro").textContent = bm && bm.error ? ("Bitcoin models unavailable this run: " + bm.error) : "Bitcoin models are not in this data file yet.";
      return;
    }
    const f = bm.fast || {};
    const s = bm.slow || {};
    const c = bm.combined || {};
    $("btc-intro").textContent = "Official decision " + (bm.as_of || "—") + " at " + (bm.decision_time || "16:00 America/New_York") +
      ". Price source: " + (bm.price_source || "—") + ". These are rebuild readings with labeled [DEFAULT] fill-ins, not Jordi Visser’s proprietary signals.";
    if (bm.provisional) {
      $("btc-provisional").hidden = false;
      $("btc-provisional").textContent = (bm.preview && bm.preview.note) || "Noon snapshot is provisional. Official Bitcoin positions stay at the last completed 16:00 New York decision.";
    } else {
      $("btc-provisional").hidden = true;
    }
    $("btc-signal-card").innerHTML = [
      '<div class="btc-row"><div><strong>Fast ensemble BTC-1.0</strong><div class="muted">Does not use CARM</div></div><div class="action-' + (f.action || "HOLD") + '">' + (f.action || "—") +
        '</div><div>' + pct(f.prev_target_pct) + " → " + pct(f.target_pct) + '<div class="muted">score ' + fmt(f.score, 2) + " / cutoff " + fmt(f.cutoff, 2) + "</div></div></div>",
      '<div class="btc-row"><div><strong>CARM ensemble</strong><div class="muted">Slow model with CARM</div></div><div>' + (s.state || "—") +
        "</div><div>" + pct(s.position_pct) + " in Bitcoin" + '<div class="muted">last action ' + ((s.last_action && s.last_action.date) || "—") + " " +
        ((s.last_action && s.last_action.type) || "") + " " + ((s.last_action && s.last_action.reason) || "") + "</div></div></div>",
      '<div class="btc-row"><div><strong>Agreement</strong><div class="muted">Both must favor Bitcoin to open</div></div><div>' + ((c.agreement && c.agreement.state) || "—") +
        "</div><div>" + pct(c.agreement && c.agreement.target_pct) + "</div></div>",
      '<div class="btc-row"><div><strong>Bitcoin 4 p.m. New York</strong><div class="muted">' + (bm.as_of || "") +
        "</div></div><div>" + fmt(bm.btc_price_4pm, 2) + '</div><div class="muted">CARM regime ' + (bm.regime || d.regime.label) +
        (bm.provisional ? " · provisional" : "") + "</div></div>",
    ].join("");

    const votes = f.votes || {};
    const det = f.four_hour_trend_detail || {};
    $("fast-votes").innerHTML = [
      ["Price breakout", votes.price_breakout, "55/20 Donchian state [DEFAULT]"],
      ["Buying pressure", votes.buying_pressure, "Up-day volume vs down-day volume, 20 days [DEFAULT]"],
      ["Four-hour trend", votes.four_hour_trend, "Raw " + fmt(det.raw, 2) + " × vol factor " + fmt(det.vol_factor, 2) + " [DEFAULT]"],
      ["Total score", f.score, "Cutoff 1.50, compared unrounded"],
      ["Bitcoin target", f.target_pct, "Max position " + pct(f.max_position_pct) + "; displayed nearest 5% is " + pct(f.target_pct_rounded5)],
    ].map((r) => "<tr><td>" + r[0] + "</td><td>" + fmt(r[1], 2) + "</td><td>" + r[2] + "</td></tr>").join("");
    $("fast-pills").innerHTML = [
      '<div class="pill">Score ' + fmt(f.score, 2) + " of 3</div>",
      '<div class="pill">Target ' + pct(f.target_pct) + "</div>",
      '<div class="pill">30-day realized vol ' + pct(f.realized_vol_30d) + "</div>",
      '<div class="pill">' + (f.action || "HOLD") + " " + pct(f.prev_target_pct) + " → " + pct(f.target_pct) + "</div>",
    ].join("");

    const sig = s.signals || {};
    $("slow-signals").innerHTML = [
      ["Price trend", yn(sig.price_trend), "A breakout above recent highs still holds. [DEFAULT] 55/20 Donchian state."],
      ["Volume", yn(sig.volume), "Up days attract more volume than down days. [DEFAULT] 20 Bitcoin days."],
      ["Mining", yn(sig.mining), "Bitcoin’s computing power is rising. [DEFAULT] 30-day mean hash rate vs 30 days earlier."],
      ["Positive count", String(s.positive_count == null ? "—" : s.positive_count), "Ordinary exit when fewer than two signals remain positive."],
      ["Position", (s.state || "—") + " · " + pct(s.position_pct), "Opening size set by volatility and held until exit. [DEFAULT]"],
    ].map((r) => "<tr><td>" + r[0] + "</td><td>" + r[1] + "</td><td>" + r[2] + "</td></tr>").join("");
    const ma = s.btc_vs_short_ma || {};
    const rw = s.recovery_watch || {};
    $("slow-gauges").innerHTML = [
      '<div class="gauge"><span class="lbl">Risk-off last 20</span><span class="val">' + (s.risk_off_last20 == null ? "—" : s.risk_off_last20) +
        '</span><span class="sub">Exit count threshold ' + (s.exit_threshold_20 || 12) + ". A single Risk-off day cannot force a sale.</span></div>",
      '<div class="gauge"><span class="lbl">Bitcoin vs 20-day average</span><span class="val">' + fmt(ma.close, 1) +
        '</span><span class="sub">Average ' + fmt(ma.ma, 1) + " · " + (ma.at_or_below ? "at or below" : "above") + " [DEFAULT]</span></div>",
      '<div class="gauge"><span class="lbl">CARM exit today</span><span class="val">' + (s.carm_exit_today ? "Yes" : "No") +
        '</span><span class="sub">Needs 12 of 20 Risk-off and Bitcoin at or below the short-term average.</span></div>',
      '<div class="gauge"><span class="lbl">Risk-off last 40</span><span class="val">' + (s.risk_off_last40 == null ? "—" : s.risk_off_last40) +
        '</span><span class="sub">Recovery-watch threshold ' + (s.recovery_threshold_40 || 32) + ".</span></div>",
      '<div class="gauge"><span class="lbl">Recovery watch</span><span class="val">' + (rw.on ? "On" : "Off") +
        '</span><span class="sub">' + (rw.on ? "Since " + (rw.since || "—") + ". Re-entry still needs a valid Bitcoin buy." : "Not in a recovery watch.") + "</span></div>",
      '<div class="gauge"><span class="lbl">Slow state</span><span class="val">' + (s.state || "—") +
        '</span><span class="sub">' + pct(s.position_pct) + " · cash earns nothing in the rebuild.</span></div>",
    ].join("");

    const chart = bm.chart || {};
    const arrows = (bm.ledger || []).map((x) => ({
      date: x.date,
      dir: x.action === "BUY" ? "up" : "down",
      color: x.action === "BUY" ? "#2f7d4a" : (x.reason === "carm_exit" ? "#d97706" : "#b23a3a"),
    }));
    drawLogPriceChart($("ledger-chart"), {
      dates: chart.dates || [], left: chart.btc || [], leftName: "BTC", arrows: arrows, logLeft: true,
    });
    $("ledger-body").innerHTML = (bm.ledger || []).slice().reverse().slice(0, 16).map((x) =>
      "<tr><td>" + x.date + "</td><td class='action-" + x.action + "'>" + x.action + "</td><td>" + (x.reason || "") +
      "</td><td>" + fmt(x.price, 2) + "</td><td>" + fmt(x.position_pct, 1) + "%</td></tr>"
    ).join("");

    const wc = bm.washout_chart || {};
    $("washout-note").textContent = bm.washout_count_note || "";
    drawLineChart($("washout-rai-chart"), {
      dates: wc.dates || [], left: wc.rai || [], leftName: "RAI", leftDigits: 0,
      markers: (wc.washout_starts || []).concat((wc.red_arrows || []).filter(Boolean)),
    });
    drawLogPriceChart($("washout-btc-chart"), {
      dates: wc.dates || [],
      left: wc.btc || [],
      right: wc.spx || [],
      leftName: "BTC",
      rightName: "S&P",
      logLeft: true,
      logRight: true,
      arrows: (wc.washout_starts || []).map((dt) => ({ date: dt, dir: "down", color: "#1b2430" }))
        .concat((wc.red_arrows || []).filter(Boolean).map((dt) => ({ date: dt, dir: "up", color: "#b23a3a" }))),
    });

    const comb = [
      ["Wait for agreement", "Hold the same coins", "Hold the same coins", c.agreement],
      ["Filter entries only", "Sell", "Follow BTC-1.0’s position size", c.filter_entries_only],
      ["Either can exit", "Sell", "Sell", c.either_can_exit],
    ];
    $("combined-body").innerHTML = comb.map((r) =>
      "<tr><td>" + r[0] + "</td><td>" + r[1] + "</td><td>" + r[2] + "</td><td>" +
      ((r[3] && r[3].state) || "—") + " · " + pct(r[3] && r[3].target_pct) + "</td></tr>"
    ).join("");

    $("returns-body-3m").innerHTML = (bm.carm_btc_returns || []).map((r) => {
      const v = r.visser || {};
      return "<tr><td>" + r.reading + "</td><td>" + signedPct(r.median_3m) + "</td><td>" +
        (r.higher_3m == null ? "—" : r.higher_3m + " of " + r.n_3m) + "</td><td>" + signedPct(v.median_3m) +
        "</td><td>" + (v.higher_3m || "—") + "</td></tr>";
    }).join("");
    $("returns-body-6m").innerHTML = (bm.carm_btc_returns || []).map((r) => {
      const v = r.visser || {};
      return "<tr><td>" + r.reading + "</td><td>" + signedPct(r.median_6m) + "</td><td>" +
        (r.higher_6m == null ? "—" : r.higher_6m + " of " + r.n_6m) + "</td><td>" + signedPct(v.median_6m) +
        "</td><td>" + (v.higher_6m || "—") + "</td></tr>";
    }).join("");

    const fy = (bm.backtest && bm.backtest.five_year) || {};
    const pv = (bm.backtest && bm.backtest.visser_five_year) || {};
    const rows5 = [
      ["Annual return", "annual_return_pct", true],
      ["Annual volatility", "annual_vol_pct", true],
      ["Sharpe", "sharpe", false],
      ["Max drawdown", "max_drawdown_pct", true],
      ["Entries", "entries", false],
    ];
    $("fivey-body").innerHTML = rows5.map((r) => {
      const key = r[1];
      const fmtv = r[2] ? signedPct : ((x) => fmt(x, key === "sharpe" ? 2 : 0));
      return "<tr><td>" + r[0] + "</td><td>" + fmtv(fy.buy_hold && fy.buy_hold[key]) + "</td><td>" +
        fmtv(pv.btc && pv.btc[key]) + "</td><td>" + fmtv(fy.fast && fy.fast[key]) + "</td><td>" +
        fmtv(pv.fast && pv.fast[key]) + "</td><td>" + fmtv(fy.slow && fy.slow[key]) + "</td><td>" +
        fmtv(pv.slow && pv.slow[key]) + "</td></tr>";
    }).join("");
    $("variant-body").innerHTML = ((bm.backtest && bm.backtest.variants_printed) || []).map((r) =>
      "<tr><td>" + r.name + "</td><td>" + signedPct(r.visser_annual_pct) + "</td><td>" +
      (r.rebuild_available ? signedPct(r.rebuild_annual_pct) : "No rebuild; rule not fully specified") + "</td></tr>"
    ).join("");
    const trips = (bm.backtest && bm.backtest.slow_round_trips) || {};
    const printed = (bm.backtest && bm.backtest.visser_full && bm.backtest.visser_full.slow) || {};
    $("trip-pills").innerHTML = [
      '<div class="pill">Rebuild round trips ' + (trips.round_trips == null ? "—" : trips.round_trips) + " · printed 37</div>",
      '<div class="pill">Rebuild ordinary / CARM exits ' + (trips.ordinary_exits == null ? "—" : trips.ordinary_exits) + " / " +
        (trips.carm_exits == null ? "—" : trips.carm_exits) + " · printed 23 / 14</div>",
      '<div class="pill">Rebuild median hold ' + (trips.median_hold_days == null ? "—" : trips.median_hold_days) + " days · printed 27</div>",
      '<div class="pill">Rebuild winners ' + (trips.winners_after_costs || "—") + " · printed 19 of 37</div>",
      '<div class="pill">Printed slow annual return to 24 Dec 2026: ' + signedPct(printed.annual_return_pct) + "</div>",
    ].join("");

    const cr = bm.credit_exercise || {};
    $("credit-gauges").innerHTML = [
      '<div class="gauge"><span class="lbl">55/20 breakout</span><span class="val">' + yn(cr.donchian_state) +
        '</span><span class="sub">Exercise state ' + (cr.state || "—") + " · " + pct(cr.position_pct) + "</span></div>",
      '<div class="gauge"><span class="lbl">HYG / IEI</span><span class="val">' + fmt(cr.hyg_iei_ratio, 4) +
        '</span><span class="sub">20-session average ' + fmt(cr.ratio_ma20, 4) + "</span></div>",
      '<div class="gauge"><span class="lbl">Days below average</span><span class="val">' + (cr.days_ratio_below_ma20 == null ? "—" : cr.days_ratio_below_ma20) +
        '</span><span class="sub">Credit exit at 3 in a row: ' + (cr.credit_exit ? "yes" : "no") + "</span></div>",
    ].join("");
    $("not-impl").innerHTML = (bm.not_implementable || []).map((x) => "<li>" + x + "</li>").join("");
  }

  fetch("data.json", { cache: "no-store" })
    .then((r) => { if (!r.ok) throw new Error("data.json " + r.status); return r.json(); })
    .then((d) => {
      render(d);
      window.addEventListener("resize", () => render(d));
    })
    .catch((err) => {
      $("mode-badge").textContent = "Data unavailable";
      $("prior-close-note").hidden = false;
      $("prior-close-note").textContent = String(err);
    });
})();
