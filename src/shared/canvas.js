/* ===== Gemeinsame Hilfen der Echtzeit-Spiele auf Canvas =====
   Eingebunden per {{include:canvas.js}} in den Weltraum- und Geschicklichkeitsspielen
   (Schwarmabwehr, Kometenfeld, Stapelturm …). Diese Spiele laufen in Echtzeit auf einem
   Canvas. Sie rechnen in einem festen Koordinatensystem aus „Einheiten“
   (z. B. 400 × 500); beim Zeichnen wird es per setTransform auf die
   tatsächliche Pixelgröße skaliert. So verhält sich das Spiel auf jedem
   Bildschirm gleich, nur die Darstellung wird größer oder kleiner. */

/* Beschreibung für common.js – alle Punkte-Spiele mit Canvas haben dieselbe Ergebniszeile:
   Stärke | Limit | n Punkte | <unit> n   (unit z. B. „Welle“, „Abschnitt“, „Etage“).
   Rangliste je Stärke und Limit: mehr Punkte zuerst, bei Gleichstand wer weiter kam. */
function scoreGame(id, unit) {
  const re = new RegExp("^" + unit + " (\\d+)$");
  return {
    id, levels: 5, unit,
    parse(f) {
      if (f.length !== 4) return null;
      const level = parseLevel(f[0]), limit = parseLimit(f[1]), points = parseCount(f[2], "Punkte"), w = re.exec(f[3]);
      return level && limit !== null && points !== null && w ? { level, limit, points, wave: Number(w[1]) } : null;
    },
    group: (r) => levelText(r.level) + " · " + limitText(r.limit),
    compare: (a, b) => (b.points - a.points) || (b.wave - a.wave),
    columns: ["Punkte", unit],
    cells: (r) => [String(r.points), String(r.wave)],
  };
}

// Zahl auf den Bereich lo … hi begrenzen.
function clamp(v, lo, hi) { return v < lo ? lo : v > hi ? hi : v; }

/* ----- Die folgenden Hilfen brauchen den Browser (nur innerhalb von „if (UI)“ aufrufen) ----- */

// Farben aus CSS-Variablen lesen (Canvas kennt keine CSS-Variablen).
// names = { kurzname: "--variable" }, Ergebnis = { kurzname: "#rrggbb" }.
// Gelesen wird am Abschnitt #game, damit dort überschriebene Farben gelten (Weltraum-Cockpit).
function cssColors(names) {
  const cs = getComputedStyle(document.getElementById("game") || document.documentElement), out = {};
  for (const [k, v] of Object.entries(names)) out[k] = cs.getPropertyValue(v).trim();
  return out;
}

// Canvas-Auflösung an die angezeigte Größe und die Pixeldichte anpassen (scharf auf HiDPI).
// Liefert den Faktor Einheiten → Pixel für ein Spielfeld vw Einheiten breit.
function fitCanvas(cv, vw) {
  const d = window.devicePixelRatio || 1, b = cv.getBoundingClientRect();
  cv.width = Math.round(b.width * d); cv.height = Math.round(b.height * d);
  return cv.width / vw;
}

// Zeigerposition (Maus/Finger) in Spielfeld-Einheiten.
function pointerAt(cv, ev, vw) {
  const b = cv.getBoundingClientRect(), k = vw / b.width;
  return [(ev.clientX - b.left) * k, (ev.clientY - b.top) * k];
}

// Gehaltene Tasten verfolgen: map = { Tastenname: Aktion }. Liefert ein Set der Aktionen,
// deren Taste gerade gedrückt ist. Verliert das Spielfeld den Fokus, gilt alles als losgelassen.
function heldKeys(target, map) {
  const held = new Set();
  target.addEventListener("keydown", (ev) => { const a = map[ev.key]; if (a) { ev.preventDefault(); held.add(a); } });
  target.addEventListener("keyup", (ev) => { const a = map[ev.key]; if (a) held.delete(a); });
  target.addEventListener("blur", () => held.clear());
  return held;
}

// Knöpfe mit data-hold="aktion": solange gedrückt, steht die Aktion im Set held (fürs Handy).
// preventDefault verhindert, dass der Knopf dem Spielfeld den Fokus wegnimmt.
function holdButtons(selector, held) {
  for (const b of document.querySelectorAll(selector)) {
    const a = b.dataset.hold;
    b.addEventListener("pointerdown", (ev) => { ev.preventDefault(); held.add(a); });
    for (const t of ["pointerup", "pointerleave", "pointercancel"]) b.addEventListener(t, () => held.delete(a));
  }
}

// Spielschleife: ruft step(dt, now) einmal je Bildschirmbild auf; dt in Sekunden,
// höchstens 0,05 – nach einem Ruckler springt so nichts durch Wände oder Gegner.
function gameLoop(step) {
  let raf = 0, last = 0, on = false;
  const tick = (now) => {
    if (!on) return;
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    step(dt, now);
    if (on) raf = requestAnimationFrame(tick);
  };
  return {
    start() { on = true; last = performance.now(); raf = requestAnimationFrame(tick); },
    stop() { on = false; cancelAnimationFrame(raf); },
  };
}

// Zeitlimit: zeigt die Restzeit im Element el an und liefert eine Funktion,
// die true meldet, sobald die Zeit abgelaufen ist (ohne Limit nie).
function limitWatch(limitMin, el) {
  const end = performance.now() + limitMin * 60000;
  let shown = -1;
  return () => {
    if (!limitMin) return false;
    const sec = Math.max(0, Math.ceil((end - performance.now()) / 1000));
    if (sec !== shown) {
      if (shown !== -1 && sec <= 10 && sec > 0) SFX.play("tick");   // letzte 10 s ticken hörbar
      shown = sec; el.textContent = fmtSec(sec); el.classList.toggle("low", sec <= 15);
    }
    return !sec;
  };
}

// Sternenhimmel: feste Liste zufälliger Sterne (aus dem Codewort, also für alle gleich).
function makeStars(rnd, n, w, h) {
  return Array.from({ length: n }, () => ({ x: rnd() * w, y: rnd() * h, r: 0.5 + rnd() * 1.1, a: 0.25 + rnd() * 0.45 }));
}

// Sterne zeichnen; mit drift > 0 ziehen sie langsam nach unten (größere schneller – wirkt räumlich).
// Sie funkeln leicht; die großen bekommen einen Lichtschein. Im Weltraum-Cockpit ist color hell.
function drawStars(ctx, stars, color, t, drift, h) {
  ctx.fillStyle = color;
  stars.forEach((s, i) => {
    const tw = 0.65 + 0.35 * Math.sin(t * (1.3 + (i % 5) * 0.4) + i);
    const y = drift ? (s.y + t * drift * s.r) % h : s.y, a = Math.min(1, s.a * 1.6) * tw;
    if (s.r > 1.2) {   // Lichtschein der hellen Sterne
      ctx.globalAlpha = a * 0.25;
      ctx.beginPath(); ctx.arc(s.x, y, s.r * 3, 0, 2 * Math.PI); ctx.fill();
    }
    ctx.globalAlpha = a;
    ctx.beginPath(); ctx.arc(s.x, y, s.r, 0, 2 * Math.PI); ctx.fill();
  });
  ctx.globalAlpha = 1;
}

/* ----- Glanz und Leuchten (nur Bild, ändern nichts am Spielablauf) ----- */

// Farbe "#rrggbb" in [r, g, b]; andere Schreibweisen ergeben Grau.
function rgbOf(c) {
  const m = /^#?([0-9a-f]{6})$/i.exec((c || "").trim());
  if (!m) return [128, 128, 128];
  const n = parseInt(m[1], 16);
  return [n >> 16, (n >> 8) & 255, n & 255];
}
// Farbe aufhellen (k > 0, bis 1 = weiß) oder abdunkeln (k < 0, bis -1 = schwarz); a = Deckkraft.
function shade(c, k, a = 1) {
  const [r, g, b] = rgbOf(c).map((v) => Math.round(k >= 0 ? v + (255 - v) * k : v * (1 + k)));
  return "rgba(" + r + "," + g + "," + b + "," + a + ")";
}
// Leuchten für alles, was danach gezeichnet wird (blur in Einheiten); glow(ctx) schaltet es ab.
function glow(ctx, color, blur) {
  const k = ctx.getTransform().a;   // shadowBlur rechnet in Pixeln, nicht in Einheiten
  ctx.shadowColor = color || "transparent"; ctx.shadowBlur = color ? blur * k : 0;
}
// Kugel mit Glanzlicht (Licht von links oben): für Bälle, Murmeln, Planeten, Kuppeln.
function orb(ctx, x, y, r, color) {
  const g = ctx.createRadialGradient(x - r * 0.35, y - r * 0.4, r * 0.1, x, y, r);
  g.addColorStop(0, shade(color, 0.6)); g.addColorStop(0.45, shade(color, 0)); g.addColorStop(1, shade(color, -0.45));
  ctx.fillStyle = g;
  ctx.beginPath(); ctx.arc(x, y, r, 0, 2 * Math.PI); ctx.fill();
}
// Weicher Lichthof um (x, y) mit Radius r (z. B. Triebwerk, Leuchtkugel, Explosion).
function halo(ctx, x, y, r, color, a = 0.6) {
  const g = ctx.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, shade(color, 0.3, a)); g.addColorStop(0.4, shade(color, 0, a * 0.45)); g.addColorStop(1, shade(color, 0, 0));
  ctx.fillStyle = g;
  ctx.beginPath(); ctx.arc(x, y, r, 0, 2 * Math.PI); ctx.fill();
}
// Rechteck mit senkrechtem Verlauf (oben heller, unten dunkler) und runden Ecken.
function gradRect(ctx, x, y, w, h, color, radius = 0) {
  const g = ctx.createLinearGradient(0, y, 0, y + h);
  g.addColorStop(0, shade(color, 0.28)); g.addColorStop(1, shade(color, -0.18));
  ctx.fillStyle = g;
  ctx.beginPath(); ctx.roundRect(x, y, w, h, radius); ctx.fill();
}

/* Funken/Partikel: const sp = sparks(); sp.burst(x, y, farbe, anzahl, tempo);
   je Bild sp.update(dt) und sp.draw(ctx). Benutzt Math.random – nur Bild, damit der
   Spielablauf (aus dem Codewort) für alle gleich bleibt. */
function sparks() {
  let list = [];
  return {
    burst(x, y, color, n = 14, speed = 120, life = 0.7, gravity = 0) {
      for (let i = 0; i < n; i++) {
        const a = Math.random() * 2 * Math.PI, v = speed * (0.3 + Math.random() * 0.7);
        list.push({ x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, t: life * (0.5 + Math.random() * 0.5), life, color, g: gravity,
                    r: 1 + Math.random() * 1.8 });
      }
    },
    // Einzelner Partikel, z. B. Abgasstrahl: Richtung (vx, vy).
    emit(x, y, vx, vy, color, life = 0.4, r = 2) { list.push({ x, y, vx, vy, t: life, life, color, g: 0, r }); },
    update(dt) {
      for (const p of list) { p.t -= dt; p.x += p.vx * dt; p.y += p.vy * dt; p.vy += p.g * dt; p.vx *= 1 - 1.5 * dt; p.vy *= 1 - 1.5 * dt; }
      list = list.filter((p) => p.t > 0);
    },
    draw(ctx) {
      ctx.save(); ctx.globalCompositeOperation = "lighter";
      for (const p of list) {
        const k = p.t / p.life;
        ctx.globalAlpha = k; ctx.fillStyle = p.color;
        ctx.beginPath(); ctx.arc(p.x, p.y, p.r * (0.5 + k), 0, 2 * Math.PI); ctx.fill();
      }
      ctx.restore();
    },
    clear() { list = []; },
  };
}

// Hinweistext („Welle 2“, „Getroffen!“ …) mittig bei (x, y) in einem abgerundeten Kasten.
function drawBanner(ctx, text, x, y, size, colors) {
  ctx.save();
  ctx.font = "800 " + size + "px system-ui, sans-serif";
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  const w = ctx.measureText(text).width + size * 1.6, h = size * 1.9;
  const a0 = ctx.globalAlpha;   // Deckkraft des Aufrufers (zum Ausblenden) beibehalten
  glow(ctx, colors.accent || colors.ink, 18);
  ctx.fillStyle = colors.panel; ctx.globalAlpha = a0 * 0.9;
  ctx.beginPath(); ctx.roundRect(x - w / 2, y - h / 2, w, h, h / 2); ctx.fill();
  glow(ctx);
  ctx.globalAlpha = a0; ctx.lineWidth = 1.5; ctx.strokeStyle = colors.accent || colors.line || colors.ink; ctx.stroke();
  ctx.fillStyle = colors.ink;
  ctx.fillText(text, x, y + size * 0.05);
  ctx.restore();
}

// Regelmäßiges Vieleck mit n Ecken um (x, y), Radius r, gedreht um rot (Bogenmaß).
function polygon(ctx, x, y, r, n, rot) {
  ctx.beginPath();
  for (let i = 0; i < n; i++) {
    const a = rot + (i * 2 * Math.PI) / n;
    ctx.lineTo(x + r * Math.cos(a), y + r * Math.sin(a));
  }
  ctx.closePath();
}

// Explosionsringe: list enthält { x, y, t (verbleibende Zeit), dur, r, color };
// jeder Ring wächst in dur Sekunden auf r an und verblasst dabei.
// Dazu ein heller Lichtblitz in der Mitte, der rasch verglüht.
function drawBursts(ctx, list) {
  for (const b of list) {
    const k = 1 - b.t / b.dur;
    if (k < 0.5) halo(ctx, b.x, b.y, b.r * (0.5 + k), b.color, 0.9 * (1 - 2 * k));
    ctx.globalAlpha = Math.max(0, 1 - k);
    ctx.strokeStyle = b.color; ctx.lineWidth = 3 * (1 - k) + 0.5;
    glow(ctx, b.color, 10);
    ctx.beginPath(); ctx.arc(b.x, b.y, 4 + b.r * k, 0, 2 * Math.PI); ctx.stroke();
    glow(ctx);
  }
  ctx.globalAlpha = 1;
}

// Punkteanzeige kurz in Warnfarbe aufleuchten lassen (CSS-Klasse .up).
function bump(el) { el.classList.add("up"); setTimeout(() => el.classList.remove("up"), 250); }
