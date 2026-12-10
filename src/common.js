"use strict";
/* =====================================================================
   Gemeinsamer Code aller Spiele
   ---------------------------------------------------------------------
   build.py kopiert diese Datei in jedes Spiel (vor den spielspezifischen
   Code). Sie besteht aus zwei Teilen:

   1. Logik ohne DOM: Zufall aus dem Codewort, Ziffern im Codewort lesen,
      Zeiten formatieren, Ergebniszeile samt Prüfcode erzeugen und wieder
      einlesen. Dieser Teil läuft auch ohne Browser (z. B. für Tests).
   2. UI: Startseite, Uhr, Ergebnisbildschirm, Kopieren und die
      Prüfseite für die Moderation (Rangliste).

   Jedes Spiel definiert danach ein Objekt GAME (Kennung, Spielstärken,
   Einlesen und Sortieren der Ergebnisse) und meldet sich mit
   UI.start(fn) an. fn wird beim Klick auf „Start“ aufgerufen.
   ===================================================================== */

/* ===== Gemeinsame Logik (ohne DOM) ===== */

// Geheimer Startwert für den Prüfcode. Wer ihn nicht kennt, kann keinen
// gültigen Code zu einer erfundenen Ergebniszeile ausrechnen (einfacher
// Schutz gegen Mogeln, keine echte Kryptografie).
const SECRET = 0x2c71e4b9;

// cyrb53: schnelle 53-Bit-Hashfunktion für Zeichenketten. Gleiche Eingabe
// (und gleicher seed) ergibt immer dieselbe Zahl. Wird für den Zufalls-
// Startwert und für den Prüfcode verwendet.
function cyrb53(str, seed = 0) {
  let h1 = 0xdeadbeef ^ seed, h2 = 0x41c6ce57 ^ seed;
  for (let i = 0; i < str.length; i++) {
    const ch = str.charCodeAt(i);
    h1 = Math.imul(h1 ^ ch, 2654435761);
    h2 = Math.imul(h2 ^ ch, 1597334677);
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  // Die beiden 32-Bit-Hälften zu einer Zahl bis 2^53 zusammensetzen.
  return 4294967296 * (2097151 & h2) + (h1 >>> 0);
}

// mulberry32: kleiner Zufallszahlengenerator mit festem Startwert a.
// Liefert eine Funktion, die bei jedem Aufruf die nächste Zahl in [0, 1)
// zurückgibt – immer dieselbe Folge für denselben Startwert.
function mulberry32(a) {
  return function () {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Zufallsquelle aus Spiel, Codewort usw.: gleiche Eingaben ergeben für alle dieselbe Folge.
// Beispiel: seeded("stapel", "kaf5fe2e", "steine") – jede Teilliste
// bekommt so ihre eigene, unabhängige Folge.
function seeded(...parts) { return mulberry32(cyrb53(parts.join("|")) % 4294967296); }
// Ganze Zufallszahl 0 … n-1 aus der Quelle rnd.
function randInt(rnd, n) { return Math.floor(rnd() * n); }
// Fisher-Yates-Mischen: mischt arr an Ort und Stelle und gibt es zurück.
function shuffle(arr, rnd) {
  for (let i = arr.length - 1; i > 0; i--) { const j = randInt(rnd, i + 1); [arr[i], arr[j]] = [arr[j], arr[i]]; }
  return arr;
}

// Codewort: alle Zeichen erlaubt, gezählt werden nur Buchstaben a–z und Ziffern (Groß-/Kleinschreibung egal).
// So ergeben „Kaf-5fe 2e“ und „kaf5fe2e“ dasselbe Spiel.
function normWord(w) { return w.toLowerCase().replace(/[^a-z0-9]/g, ""); }
// Name: Leerraum zusammenfassen, „|“ entfernen (das ist das Trennzeichen der Ergebniszeile).
function normName(n) { return n.trim().replace(/\s+/g, " ").replace(/\|/g, ""); }
// Ein Feld der Ergebniszeile beim Einlesen säubern.
function normField(f) { return f.trim().replace(/\s+/g, " "); }

// Zeit in Zehntelsekunden als „m:ss,z“, z. B. 754 → „1:15,4“.
function fmtTenths(t) {
  const m = Math.floor(t / 600), s = Math.floor(t / 10) % 60;
  return m + ":" + String(s).padStart(2, "0") + "," + (t % 10);
}
// Umkehrung von fmtTenths; null, wenn der Text nicht passt.
function parseTenths(s) {
  const m = /^(\d+):([0-5]\d),(\d)$/.exec(s);
  return m ? Number(m[1]) * 600 + Number(m[2]) * 10 + Number(m[3]) : null;
}
// Sekunden als „m:ss“ für die Uhranzeige.
function fmtSec(sec) { return Math.floor(sec / 60) + ":" + String(sec % 60).padStart(2, "0"); }

/* Einstellungen als Ziffern im Codewort, an beliebiger Stelle und der Reihe nach gelesen:
   1. Ziffer = Zeitlimit in Minuten (0 = ohne), 2. = Spielstärke, 3. = Satz (0 Standard, 1 eigene),
   alle weiteren zusammen = Anzahl. Beispiel „kaf5fe2e012“: 5 Minuten, Stärke 2, 12 aus dem Standardsatz.
   Das Zeitlimit steht vorn, damit „ohne Limit“ (alle Level bis zum Ende) mit einer einzigen 0 geht.
   Spiele ohne eine dieser Einstellungen übergehen die Ziffer an ihrer Stelle.
   Liefert { level, limit, set, count } als Zahlen; fehlende Angaben sind null. */
function wordCode(word) {
  // Alle Ziffern des Wortes der Reihe nach, z. B. „kaf5fe2e012“ → [5, 2, 0, 1, 2].
  const d = (word.match(/\d/g) || []).map(Number);
  return { limit: d[0] ?? null, level: d[1] ?? null, set: d[2] ?? null, count: d.length > 3 ? Number(d.slice(3).join("")) : null };
}
// Ein Codewort braucht mindestens einen Buchstaben, sonst wäre es nur eine Zahl.
function validWord(word) { return /[a-z]/.test(word); }

// Höchste Spielstärke: GAME.levels ist true (Stärke 1–3) oder die höchste Stärke als Zahl.
function maxLevel() { return GAME.levels === true ? 3 : GAME.levels || 0; }

/* Die folgenden Paare xxxText / parseXxx erzeugen die Felder der
   Ergebniszeile und lesen sie auf der Prüfseite wieder ein. Beide Seiten
   müssen exakt zusammenpassen, sonst wird eine Zeile nicht erkannt.
   Die parse-Funktionen liefern null, wenn der Text nicht passt. */
function levelText(l) { return "Stärke " + l; }
function parseLevel(s) {
  // „ae“ statt „ä“ erlauben, falls ein Programm beim Einfügen Umlaute ersetzt.
  const m = /^St(?:ä|ae)rke ([1-9])$/.exec(s);
  return m && Number(m[1]) <= maxLevel() ? Number(m[1]) : null;
}
function limitText(min) { return min ? "Limit " + min + " Min" : "ohne Limit"; }
function parseLimit(s) {
  if (s === "ohne Limit") return 0;
  const m = /^Limit (\d+) Min$/.exec(s);
  return m ? Number(m[1]) : null;
}
function solvedText(solved, tenths) { return solved ? "gelöst " + fmtTenths(tenths) : "nicht gelöst"; }
function parseSolved(s) {
  if (s === "nicht gelöst") return { solved: false, tenths: null };
  const m = /^gelöst (.+)$/.exec(s), t = m ? parseTenths(m[1]) : null;
  return t === null ? null : { solved: true, tenths: t };
}
// „<Zahl> <Einheit>“, z. B. parseCount("120 Punkte", "Punkte") → 120.
function parseCount(s, unit) {
  const m = new RegExp("^(-?\\d+) " + unit + "$").exec(s);
  return m ? Number(m[1]) : null;
}
// „<a>/<b> <Einheit>“, z. B. parseRatio("4/5 erraten", "erraten") → [4, 5].
function parseRatio(s, unit) {
  const m = new RegExp("^(\\d+)/(\\d+) " + unit + "$").exec(s);
  return m ? [Number(m[1]), Number(m[2])] : null;
}

// Prüfcode „XXXX-XXXX“: Hash über Spiel, Name, Codewort und alle Felder
// mit dem geheimen Startwert. Ändert jemand in der Zeile auch nur ein
// Zeichen (z. B. die Punkte), passt der Code nicht mehr.
function makeCode(id, name, word, fields) {
  const h = cyrb53([id, name, word, ...fields].join("|"), SECRET);
  const s = h.toString(36).toUpperCase().padStart(11, "0").slice(-8);
  return s.slice(0, 4) + "-" + s.slice(4);
}

// Ergebniszeile: Name | Rätsel <wort> | <Felder des Spiels> | Prüfcode
function resultLine(id, name, word, fields) {
  return [name, "Rätsel " + word, ...fields, makeCode(id, name, word, fields)].join(" | ");
}

// Findet Ergebniszeilen in beliebigem eingefügtem Text (Tabelle, Kommentare …).
// Gruppen: 1 = Name, 2 = Codewort, 3 = alle Felder dazwischen (mit „|“), 4 = Prüfcode.
const LINE_RE = /([^|\n\t]+?)\s*\|\s*R(?:ä|ae)tsel\s+([^|\n\t]+?)((?:\s*\|\s*[^|\n\t]+?)+?)\s*\|\s*([0-9A-Z]{4}-[0-9A-Z]{4})(?![0-9A-Z])/g;

// Zeilen anderer Spiele (anderes Format) werden übergangen.
// Liefert je erkannter Zeile das von GAME.parse gelieferte Objekt, ergänzt
// um name, word und valid (stimmt der Prüfcode?).
function parseResults(text, game) {
  const out = [];
  for (const m of text.matchAll(LINE_RE)) {
    const name = normName(m[1]), word = normWord(m[2]);
    const fields = m[3].split("|").slice(1).map(normField);
    const rec = game.parse(fields);
    if (rec) out.push({ ...rec, name, word, valid: makeCode(game.id, name, word, fields) === m[4] });
  }
  return out;
}

/* ===== Töne (Web Audio, ohne Sounddateien) =====
   Alle Klänge werden im Browser erzeugt (Oszillatoren und Rauschen), die Spiele bleiben
   so einzelne Dateien ohne Netzwerkzugriffe. Aufruf: SFX.play("good"), mit Tonhöhe
   SFX.play("coin", 1.5) (Faktor auf alle Frequenzen). Der Knopf oben rechts schaltet
   den Ton für diese Seite ab (SFX.on). Ohne Browser tut SFX nichts.
   Klänge: click, tap, start, good, bad, win, lose, coin, level, tick, shoot, laser,
   boom, hit, thud, bounce, whoosh, pop, drop, note (Tonhöhe = Faktor auf 440 Hz). */
const SFX = (function () {
  const AC = typeof window !== "undefined" && (window.AudioContext || window.webkitAudioContext);
  let ac = null, master = null, noiseBuf = null, on = true;
  const last = {};   // Zeitpunkt des letzten Klangs je Art (gegen Dauerfeuer in Kettenreaktionen)

  // Audio erst beim ersten Ton anlegen (Browser erlauben das erst nach einer Bedienung).
  function ready() {
    if (!AC || !on) return false;
    if (!ac) {
      try { ac = new AC(); } catch { return false; }
      const comp = ac.createDynamicsCompressor();
      master = ac.createGain(); master.gain.value = 0.32;
      master.connect(comp); comp.connect(ac.destination);
      noiseBuf = ac.createBuffer(1, ac.sampleRate, ac.sampleRate);
      const d = noiseBuf.getChannelData(0);
      for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    }
    if (ac.state === "suspended") ac.resume();
    return true;
  }

  // Ein Ton: Frequenz f (Hz), Dauer dur (s); o.type Wellenform, o.vol Lautstärke,
  // o.to Zielfrequenz (Gleiten), o.at Verzögerung (s).
  function tone(f, dur, o = {}) {
    const t0 = ac.currentTime + (o.at || 0), osc = ac.createOscillator(), g = ac.createGain();
    osc.type = o.type || "sine";
    osc.frequency.setValueAtTime(f, t0);
    if (o.to) osc.frequency.exponentialRampToValueAtTime(o.to, t0 + dur);
    g.gain.setValueAtTime(0.0001, t0);
    g.gain.exponentialRampToValueAtTime(o.vol ?? 0.4, t0 + (o.attack ?? 0.006));
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    osc.connect(g); g.connect(master);
    osc.start(t0); osc.stop(t0 + dur + 0.03);
  }
  // Rauschen durch einen Filter (o.filter lowpass/bandpass/highpass, o.f Frequenz, o.to Ziel).
  function noise(dur, o = {}) {
    const t0 = ac.currentTime + (o.at || 0), src = ac.createBufferSource(), flt = ac.createBiquadFilter(), g = ac.createGain();
    src.buffer = noiseBuf; src.loop = true;
    flt.type = o.filter || "lowpass"; flt.Q.value = o.q ?? 1;
    flt.frequency.setValueAtTime(o.f || 2000, t0);
    if (o.to) flt.frequency.exponentialRampToValueAtTime(o.to, t0 + dur);
    g.gain.setValueAtTime(o.vol ?? 0.4, t0);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    src.connect(flt); flt.connect(g); g.connect(master);
    src.start(t0); src.stop(t0 + dur + 0.03);
  }
  // Tonfolge: Liste von Frequenzen im Abstand step (s).
  const run = (fs, step, dur, o) => fs.forEach((f, i) => tone(f, dur, { ...o, at: i * step }));

  // k = Tonhöhenfaktor (1 = normal)
  const SOUNDS = {
    click: (k) => tone(900 * k, 0.04, { type: "triangle", vol: 0.12 }),
    tap: (k) => tone(520 * k, 0.09, { type: "sine", to: 780 * k, vol: 0.3 }),
    start: (k) => run([392, 523, 659, 784].map((f) => f * k), 0.07, 0.16, { type: "triangle", vol: 0.3 }),
    good: (k) => run([660 * k, 990 * k], 0.08, 0.16, { type: "triangle", vol: 0.35 }),
    bad: (k) => { tone(220 * k, 0.28, { type: "sawtooth", to: 110 * k, vol: 0.18 }); tone(233 * k, 0.28, { type: "square", to: 116 * k, vol: 0.08 }); },
    win: (k) => { run([523, 659, 784, 1047].map((f) => f * k), 0.11, 0.3, { type: "triangle", vol: 0.32 });
                  run([1047 * k, 1319 * k], 0.12, 0.5, { type: "sine", vol: 0.2, at: 0 }); },
    lose: (k) => run([392, 330, 262, 196].map((f) => f * k), 0.16, 0.3, { type: "triangle", vol: 0.28 }),
    coin: (k) => { tone(988 * k, 0.08, { type: "square", vol: 0.13 }); tone(1319 * k, 0.25, { type: "square", vol: 0.13, at: 0.07 }); },
    level: (k) => run([523, 659, 784, 1047, 1319].map((f) => f * k), 0.06, 0.18, { type: "square", vol: 0.12 }),
    tick: (k) => tone(1500 * k, 0.03, { type: "sine", vol: 0.25 }),
    shoot: (k) => tone(1100 * k, 0.12, { type: "square", to: 260 * k, vol: 0.1 }),
    laser: (k) => tone(1600 * k, 0.18, { type: "sawtooth", to: 300 * k, vol: 0.09 }),
    boom: (k) => { noise(0.6, { f: 1400 * k, to: 60, vol: 0.55 }); tone(110 * k, 0.4, { to: 40, vol: 0.4 }); },
    hit: (k) => { noise(0.14, { filter: "bandpass", f: 1800 * k, to: 400, vol: 0.4, q: 2 }); tone(240 * k, 0.1, { type: "square", to: 120, vol: 0.12 }); },
    thud: (k) => { tone(140 * k, 0.18, { to: 50 * k, vol: 0.5 }); noise(0.08, { f: 600, vol: 0.2 }); },
    bounce: (k) => tone(300 * k, 0.12, { type: "sine", to: 620 * k, vol: 0.3 }),
    whoosh: (k) => noise(0.35, { filter: "bandpass", f: 400 * k, to: 2600 * k, vol: 0.25, q: 3 }),
    pop: (k) => tone(700 * k, 0.07, { type: "sine", to: 1400 * k, vol: 0.3 }),
    drop: (k) => tone(800 * k, 0.15, { type: "sine", to: 300 * k, vol: 0.25 }),
    note: (k) => { tone(440 * k, 0.45, { type: "triangle", vol: 0.32 }); tone(880 * k, 0.3, { type: "sine", vol: 0.08 }); },
  };

  return {
    play(name, k = 1) {
      if (!ready() || !SOUNDS[name]) return;
      const now = ac.currentTime;
      if (now - (last[name] ?? -1) < 0.03) return;   // dieselbe Art höchstens alle 30 ms
      last[name] = now;
      try { SOUNDS[name](k); } catch { /* Ton ist Beiwerk – Fehler nie ins Spiel durchreichen */ }
    },
    get on() { return on; },
    set on(v) { on = !!v; if (!on && ac) ac.suspend(); },
    // Element kurz grün aufleuchten (ok) oder rot schütteln lassen, mit passendem Ton.
    flash(node, ok, sound = true) {
      if (sound) this.play(ok ? "good" : "bad");
      if (!node) return;
      const c = ok ? "flash-ok" : "flash-bad";
      node.classList.remove(c); void node.offsetWidth; node.classList.add(c);
      setTimeout(() => node.classList.remove(c), 500);
    },
  };
})();

/* ===== Gemeinsame Oberfläche ===== */
// Ohne Browser (kein document) bleibt UI null; die Spiele prüfen das mit
// „if (UI)“, damit ihre Logik auch allein getestet werden kann.
const UI = typeof document === "undefined" ? null : (function () {
  // Dauerbetrieb, z. B. für einen Stand, an dem nacheinander gespielt wird: Aufruf mit
  // „?dauer“ (auch „?dauer=1“; „?dauer=0“ schaltet ihn ab). Dann zeigt das Ergebnis den
  // Knopf „Nächstes Spiel“, der zur Startseite zurückführt.
  const dauer = new URLSearchParams(location.search).get("dauer");
  const CONTINUOUS = dauer !== null && dauer !== "0";

  // Kurzformen: $("id") holt ein Element, show("id") zeigt genau einen der
  // Abschnitte setup / game / done / verify, el() baut ein neues Element.
  const $ = (id) => document.getElementById(id);
  const show = (id) => document.querySelectorAll("main > section").forEach((s) => (s.hidden = s.id !== id));
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  };
  // player: { name, word, limit, level } der laufenden Runde.
  // onStart: vom Spiel über UI.start() gesetzte Startfunktion.
  let player = null, onStart = () => {};

  // Spiel starten; onStart darf einen Fehlertext liefern, dann bleibt die Startseite stehen.
  $("startBtn").addEventListener("click", () => {
    const err = (t) => ($("setupErr").textContent = t);
    const name = normName($("name").value), word = normWord($("word").value);
    if (!name) return err("Bitte deinen Namen eingeben.");
    if (!word) return err("Bitte das Codewort eingeben.");
    if (!validWord(word)) return err("Das Codewort braucht mindestens einen Buchstaben a–z – bitte prüfen.");
    const code = wordCode(word);
    // Spiele ohne Zeitlimit haben kein Element „limit“; die 1. Ziffer gilt dort nicht.
    // Ohne Ziffer gilt das Standard-Zeitlimit aus data-default (von build.py gesetzt).
    const limit = !$("limit") ? 0 : code.limit ?? Number($("limit").dataset.default);
    let level = 0;
    if (GAME.levels) {
      // Ohne Ziffer gilt Stärke 3, 0 als Stärke 1, eine größere Ziffer als die höchste Stärke als die höchste.
      level = Math.min(Math.max(code.level ?? 3, 1), maxLevel());
    }
    player = { name, word, limit, level };
    err("");
    show("game");
    const msg = onStart(player);
    if (msg) { show("setup"); err(msg); } else SFX.play("start");
  });

  // Ton an/aus (Knopf oben rechts); jeder Knopf klickt leise – außer den Steuerknöpfen
  // der Echtzeit-Spiele (data-hold, .pad) und Start, das seinen eigenen Klang hat.
  $("sfxBtn").addEventListener("click", () => {
    SFX.on = !SFX.on;
    $("sfxBtn").textContent = SFX.on ? "🔊" : "🔇";
    $("sfxBtn").setAttribute("aria-pressed", SFX.on);
    SFX.play("tap");
  });
  document.addEventListener("click", (ev) => {
    const b = ev.target.closest("button");
    if (b && !b.disabled && !b.dataset.hold && !b.closest(".pad") && b.id !== "startBtn" && b.id !== "sfxBtn") SFX.play("click");
  });

  // Konfetti in den Farben des Spiels (nur Bild, fällt einmal herunter).
  function celebrate() {
    const box = el("div", "confetti"), cs = getComputedStyle(document.documentElement);
    const cols = ["--accent", "--accent-2", "--lamp", "--ok", "--p2", "--p5"].map((v) => cs.getPropertyValue(v).trim());
    for (let i = 0; i < 70; i++) {
      const c = el("i");
      c.style.left = Math.random() * 100 + "vw";
      c.style.background = cols[i % cols.length];
      c.style.setProperty("--dx", (Math.random() * 160 - 80) + "px");
      c.style.setProperty("--rot", (Math.random() * 900 - 450) + "deg");
      c.style.animationDuration = 1.6 + Math.random() * 1.6 + "s";
      c.style.animationDelay = Math.random() * 0.5 + "s";
      box.appendChild(c);
    }
    document.body.appendChild(box);
    setTimeout(() => box.remove(), 4000);
  }

  // Knöpfe mit data-show="abschnitt" schalten zwischen den Abschnitten um.
  for (const b of document.querySelectorAll("[data-show]")) b.addEventListener("click", () => show(b.dataset.show));

  // Uhr im Element: zählt hoch, mit Limit (Minuten) herunter und ruft bei Ablauf onTimeout.
  // Liefert { stop, tenths }: stop() hält an und gibt die Zeit in
  // Zehntelsekunden zurück, tenths() liest sie ab, ohne anzuhalten.
  function clock(target, limitMin, onTimeout) {
    const t0 = performance.now(), end = limitMin * 60000;
    let id = 0, last = "";
    // Vergangene Zeit in ms, nie mehr als das Limit.
    const elapsed = () => Math.min(performance.now() - t0, end || Infinity);
    const stop = () => { clearInterval(id); return Math.round(elapsed() / 100); };
    const upd = () => {
      const ms = elapsed();
      const txt = fmtSec(end ? Math.ceil((end - ms) / 1000) : Math.floor(ms / 1000));
      if (txt !== last) {   // nur bei Änderung neu schreiben; letzte 10 s ticken hörbar
        target.textContent = last = txt;
        if (end && end - ms <= 10000 && end - ms > 0) SFX.play("tick");
      }
      target.classList.toggle("low", !!end && end - ms <= 15000);   // letzte 15 s hervorheben
      if (end && ms >= end) { stop(); onTimeout(); }
    };
    id = setInterval(upd, 100);
    upd();
    return { stop, tenths: () => Math.round(elapsed() / 100) };
  }

  // Ergebnisbildschirm füllen und nach delay ms anzeigen.
  // fields: die spielspezifischen Felder der Ergebniszeile;
  // extra: optionaler Block darunter (z. B. die Lösung).
  function finish({ title, ok = true, text, fields, extra = null, delay = 900 }) {
    $("doneTitle").textContent = title;
    $("doneTitle").className = "big " + (ok ? "ok" : "bad");
    $("doneText").textContent = text;
    $("resultLine").textContent = resultLine(GAME.id, player.name, player.word, fields);
    $("copyHint").textContent = "Füge die Zeile dort ein, wo die Ergebnisse gesammelt werden (Tabelle, Chat oder Kommentar).";
    $("doneExtra").replaceChildren(...(extra ? [extra] : []));
    $("nextBtn").hidden = !CONTINUOUS;
    setTimeout(() => {
      show("done");
      SFX.play(ok ? "win" : "lose");
      if (ok) celebrate();
    }, delay);
  }

  // Dauerbetrieb: zurück zur Startseite für die nächste Person. Der Name wird geleert,
  // das Codewort bleibt stehen (alle spielen dieselbe Runde). Jedes Spiel setzt beim
  // nächsten Start über seine Startfunktion seinen ganzen Zustand neu.
  $("nextBtn").addEventListener("click", () => {
    $("name").value = "";
    $("setupErr").textContent = "";
    show("setup");
    $("name").focus();
  });

  // In die Zwischenablage kopieren; geht das nicht (z. B. Datei ohne
  // https geöffnet), wird der Text markiert und man kopiert mit Strg+C.
  async function copyText(text, node, hint) {
    try {
      await navigator.clipboard.writeText(text);
      hint.textContent = "Kopiert – jetzt dort einfügen, wo die Ergebnisse gesammelt werden (Strg+V).";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(node);
      const sel = getSelection(); sel.removeAllRanges(); sel.addRange(range);
      hint.textContent = "Text ist markiert – mit Strg+C kopieren.";
    }
  }
  $("copyBtn").addEventListener("click", () => copyText($("resultLine").textContent, $("resultLine"), $("copyHint")));

  // Prüfseite: eingefügten Text nach Ergebniszeilen durchsuchen, Codes
  // prüfen und je Codewort und Einstellung eine Rangliste ausgeben.
  $("verifyBtn").addEventListener("click", () => {
    const out = $("verifyOut");
    out.textContent = "";
    const results = parseResults($("verifyIn").value, GAME);
    if (!results.length) return out.appendChild(el("p", "err", "Keine Ergebniszeilen dieses Spiels gefunden."));
    // Gruppieren: nur Ergebnisse mit gleichem Codewort und gleichen
    // Einstellungen (GAME.group) sind miteinander vergleichbar.
    const groups = new Map();
    for (const r of results) {
      const key = "Rätsel „" + r.word + "“ · " + GAME.group(r);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(r);
    }
    for (const [key, list] of groups) {
      const h = el("p"); h.appendChild(el("strong", "", key)); out.appendChild(h);
      // Gültige Zeilen zuerst, darin nach der Wertung des Spiels sortiert.
      list.sort((a, b) => (b.valid - a.valid) || GAME.compare(a, b));
      const tbl = el("table"), head = el("tr"), body = el("tbody");
      for (const t of ["Platz", "Name", ...GAME.columns, "Code"]) head.appendChild(el("th", "", t));
      tbl.appendChild(el("thead")).appendChild(head);
      tbl.appendChild(body);
      let place = 0;
      for (const r of list) {
        const tr = el("tr");
        // Ungültige Zeilen bekommen keinen Platz („–“).
        tr.appendChild(el("td", "num", r.valid ? String(++place) : "–"));
        tr.appendChild(el("td", "", r.name));
        for (const v of GAME.cells(r)) tr.appendChild(el("td", "num", v));
        tr.appendChild(el("td", r.valid ? "ok" : "bad", r.valid ? "✓ gültig" : "✗ ungültig"));
        body.appendChild(tr);
      }
      out.appendChild(tbl);
    }
  });

  // Lösungsblock für den Ergebnisbildschirm: Überschrift, Erläuterung, dann die Inhalte.
  function solution(title, note, ...nodes) {
    const box = el("div", "solution");
    box.appendChild(el("p")).appendChild(el("strong", "", title));
    if (note) box.appendChild(el("p", "hint", note));
    box.append(...nodes);
    return box;
  }

  // Was die Spiele vom gemeinsamen Teil benutzen.
  return { $, el, show, clock, finish, copyText, solution, start: (fn) => (onStart = fn), get player() { return player; } };
})();
