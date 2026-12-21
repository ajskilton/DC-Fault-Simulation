/* Schematic of one converter as netgen.py builds it (capacitor / bridge2l / npc).
 * Classic script: defines window.convSchematic(p, name, vSys) -> SVG element.
 * p = effective converter parameters (defaults merged). One AC phase leg is
 * drawn for bridge2l and npc; the other two are identical (120° apart). */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const SUF = [[1e9, "G"], [1e6, "M"], [1e3, "k"], [1, ""], [1e-3, "m"], [1e-6, "µ"], [1e-9, "n"]];
  function val(x, unit) {
    if (x === null || x === undefined || x === "") return "";
    const n = typeof x === "number" ? x : window.netgenNum(x);
    if (!Number.isFinite(n)) return String(x) + " " + unit;
    if (n === 0) return "0 " + unit;
    for (const [f, s] of SUF) if (Math.abs(n) >= f * 0.9999999) return `${+(n / f).toPrecision(3)} ${s}${unit}`;
    return `${n.toExponential(2)} ${unit}`;
  }

  function Drawing(w, h) {
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
    svg.setAttribute("class", "schem");
    const add = (tag, attrs, text) => {
      const e = document.createElementNS(NS, tag);
      for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
      if (text !== undefined) e.textContent = text;
      svg.append(e);
      return e;
    };
    const d = {
      svg,
      wire(...pts) { add("polyline", { points: pts.map((p) => p.join(",")).join(" "), class: "w" }); },
      dot(x, y) { add("circle", { cx: x, cy: y, r: 2.6, class: "dot" }); },
      text(x, y, s, cls = "", anchor = "start") { add("text", { x, y, class: cls, "text-anchor": anchor }, s); },
      term(x, y, s) {
        add("circle", { cx: x, cy: y, r: 3.5, class: "term" });
        add("text", { x: x + 7, y: y + 4, class: "tl" }, s);
      },
      net(x, y, s, dir = 1) {   // net label flag
        add("text", { x: x + dir * 5, y: y - 4, class: "net", "text-anchor": dir > 0 ? "start" : "end" }, s);
      },
      gnd(x, y) {
        add("path", { d: `M${x},${y} v6 M${x - 9},${y + 6} h18 M${x - 5.5},${y + 10} h11 M${x - 2},${y + 14} h4`, class: "w" });
      },
      /* two-terminal component from (x1,y1) to (x2,y2); kind: R C D L V */
      comp(kind, x1, y1, x2, y2, label, sub, side = 1) {
        const half = { R: 14, C: 3, D: 8, L: 16, V: 11 }[kind];
        const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy);
        const ux = dx / len, uy = dy / len;
        const cx = (x1 + x2) / 2, cy = (y1 + y2) / 2;
        this.wire([x1, y1], [cx - ux * half, cy - uy * half]);
        this.wire([cx + ux * half, cy + uy * half], [x2, y2]);
        const g = document.createElementNS(NS, "g");
        g.setAttribute("transform", `translate(${cx},${cy}) rotate(${(Math.atan2(dy, dx) * 180) / Math.PI})`);
        const body = {
          R: '<path class="w" d="M-14,0 l2.33,-5 l4.67,10 l4.67,-10 l4.67,10 l4.67,-10 l4.67,10 l2.33,-5"/>',
          C: '<path class="w" d="M-3,-9 v18 M3,-9 v18"/>',
          D: '<path class="dio" d="M-8,-7 L-8,7 L7,0 Z"/><path class="w" d="M7.5,-7 v14"/>',
          L: '<path class="w" d="M-16,0 a4,4 0 0 1 8,0 a4,4 0 0 1 8,0 a4,4 0 0 1 8,0 a4,4 0 0 1 8,0"/>',
          V: '<circle class="w" r="11" fill="#fff"/><path class="w" d="M-6,0 q3,-7 6,0 t6,0"/>',
        }[kind];
        g.innerHTML = body;
        svg.append(g);
        const vertical = Math.abs(dy) > Math.abs(dx);
        if (vertical) {
          const x = cx + side * 13, anchor = side > 0 ? "start" : "end";
          this.text(x, cy - (sub ? 2 : -4), label, "cl", anchor);
          if (sub) this.text(x, cy + 10, sub, "cv", anchor);
        } else {
          this.text(cx, cy - 13 - (sub ? 10 : 0), label, "cl", "middle");
          if (sub) this.text(cx, cy - 13, sub, "cv", "middle");
        }
      },
    };
    return d;
  }

  /* common DC side: capacitors at xC, midpoint row yM, NER to S, earthing */
  function dcSide(d, p, T, vp, g) {
    const { xC, yP, yM, yN, xT } = g;
    d.comp("C", xC, yP, xC, yM, `C${T}_DCP`, `${val(p.c_pole, "F")}, ${val(vp, "V")}`, 1);
    d.comp("C", xC, yM, xC, yN, `C${T}_DCN`, `${val(p.c_pole, "F")}, ${val(vp, "V")}`, 1);
    const xe = xC + 70;
    d.wire([xC, yM], [xe + 15, yM]);
    d.dot(xC, yM);
    d.net(xC, yM, "M", -1);
    // NER to sheath bus
    d.comp("R", xe + 15, yM, xT - 34, yM, `R${T}_NER`, val(p.ner_ohm, "Ω"));
    d.wire([xT - 34, yM], [xT, yM]);
    d.term(xT, yM, "S");
    // optional sheath -> earth
    const se = p.sheath_earth_ohm;
    if (se !== null && se !== undefined && se !== "") {
      const xs = xT - 16;
      d.dot(xs, yM);
      d.wire([xs, yM], [xs, yM + 30]);
      d.comp("R", xs, yM + 30, xs, yM + 80, `R${T}_SE`, val(se, "Ω"), -1);
      d.gnd(xs, yM + 80);
    }
    // midpoint earthing
    const me = window.netgenNum(p.midpoint_earth_ohm ?? 0);
    d.dot(xe, yM);
    if (me) {
      d.comp("R", xe, yM, xe, yM + 50, `R${T}_MID`, val(me, "Ω"), 1);
      d.gnd(xe, yM + 50);
    } else {
      d.wire([xe, yM], [xe, yM + 18]);
      d.gnd(xe, yM + 18);
    }
    d.term(xT, yP, "P");
    d.term(xT, yN, "N");
    return me ? `M = ${T}_M (earthed via ${val(me, "Ω")})` : "M = earth node 0";
  }

  function acSide(d, p, T, xLeg, yM, ph) {
    // x -- L choke -- src -- R_source -- vs -- V -- star
    const xs = 52;
    d.comp("L", xLeg, yM, xLeg - 66, yM, `L${T}_CH${ph}`, val(p.l_choke, "H"));
    d.comp("R", xLeg - 66, yM, xs + 30, yM, `R${T}_RS${ph}`, val(p.r_source, "Ω"));
    d.wire([xs + 30, yM], [xs, yM]);
    const yv = yM + 54;
    d.comp("V", xs, yM, xs, yv, `V${T}_AC${ph}`, `${val(p.v_phase_pk, "V")} pk`, 1);
    d.text(xs + 13, yM + 47, `${val(p.f, "Hz")}, α = ${+(+window.netgenNum(p.alpha_deg)).toFixed(1)}°`, "cv");
    if (p.star_earthed === false || p.star_earthed === "false") {
      d.comp("R", xs, yv, xs, yv + 44, `R${T}_STAR`, "1 MΩ", 1);
      d.gnd(xs, yv + 44);
      d.net(xs, yv + 4, "star", -1);
    } else {
      d.wire([xs, yv], [xs, yv + 14]);
      d.net(xs, yv + 22, "star = M", -1);
      d.dot(xs, yv + 14);
    }
  }

  window.convSchematic = function (p, T, vSys) {
    const type = p.type || "capacitor";
    const vp = p.v_pole === null || p.v_pole === undefined || p.v_pole === "" ? vSys : p.v_pole;
    const W = 500, H = type === "npc" ? 380 : 300;
    const d = Drawing(W, H);
    const g = { xC: 300, yP: 26, yN: H - 34, yM: type === "npc" ? 190 : 150, xT: 476 };
    const xLeg = 200;
    const { yP, yN, yM, xC } = g;
    let notes = [];
    // rails
    const xRail0 = xLeg;
    d.wire([xRail0, yP], [g.xT, yP]);
    d.wire([xRail0, yN], [g.xT, yN]);
    d.dot(xC, yP); d.dot(xC, yN);
    notes.push(dcSide(d, p, T, vp, g));

    if (type === "capacitor") {
      if (p.freewheel_diodes !== false && p.freewheel_diodes !== "false") {
        d.comp("D", xLeg, yM, xLeg, yP, `D${T}_D1`, "M → P", -1);
        d.comp("D", xLeg, yN, xLeg, yM, `D${T}_D2`, "N → M", -1);
        d.wire([xLeg, yM], [xC, yM]);
        d.dot(xLeg, yM);
      } else {
        notes.push("no freewheel diodes");
      }
    } else if (type === "bridge2l") {
      d.comp("D", xLeg, yM, xLeg, yP, `D${T}_Dua`, null, -1);
      d.comp("D", xLeg, yN, xLeg, yM, `D${T}_Dla`, null, -1);
      d.dot(xLeg, yM);
      d.net(xLeg, yM, `${T}_a`, 1);
      acSide(d, p, T, xLeg, yM, "a");
      notes.push("phase a shown; b and c legs identical");
    } else if (type === "npc") {
      const yu = (yP + yM) / 2, yl = (yM + yN) / 2, xk = 252;
      d.comp("D", xLeg, yu, xLeg, yP, `D${T}_D1a`, null, -1);
      d.comp("D", xLeg, yM, xLeg, yu, `D${T}_D2a`, null, -1);
      d.comp("D", xLeg, yl, xLeg, yM, `D${T}_D3a`, null, -1);
      d.comp("D", xLeg, yN, xLeg, yl, `D${T}_D4a`, null, -1);
      // clamp diodes: M -> u, l -> M
      d.wire([xLeg, yu], [xk, yu]); d.dot(xLeg, yu);
      d.wire([xLeg, yl], [xk, yl]); d.dot(xLeg, yl);
      d.comp("D", xk, yM, xk, yu, `D${T}_Dc1a`, null, 1);
      d.comp("D", xk, yl, xk, yM, `D${T}_Dc2a`, null, 1);
      d.wire([xk, yM], [xC, yM]); d.dot(xk, yM);
      d.dot(xLeg, yM);
      d.net(xLeg, yM, `${T}_a`, 1);
      acSide(d, p, T, xLeg, yM, "a");
      notes.push("phase a shown; b and c legs identical; IGBTs blocked (diodes only)");
    }
    return { svg: d.svg, notes };
  };
})();
