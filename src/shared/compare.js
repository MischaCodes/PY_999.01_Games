// Vergleichsreihen (src/data/vergleich.txt): „Frage | Sortierung | Einheit | Ding = Zahl; …“, # am Anfang = Kommentar.
// Gemeinsam genutzt von Größer/Kleiner und Reihenfolge (per include in build.py).

// Zahl in deutscher Schreibweise („12.500“, „3,5“); null, wenn keine Zahl.
function parseNum(s) {
  s = s.trim().replace(/[\s'’]/g, "");
  if (!/^-?[\d.,]+$/.test(s)) return null;
  if (s.includes(",")) s = s.replace(/\./g, "").replace(",", ".");
  else if (/^-?\d{1,3}(\.\d{3})+$/.test(s)) s = s.replace(/\./g, "");
  const v = Number(s);
  return Number.isFinite(v) ? v : null;
}

// Text einer Vergleichsdatei → [{ ask, sort, unit, items: [[Ding, Zahl], …] }, …].
function parseCompareText(text) {
  const out = [];
  for (const line of text.split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("#"))) {
    const [ask, sort, unit, list] = line.split("|").map((x) => x.trim());
    const items = (list || "").split(";").map((p) => p.split("=").map((x) => x.trim()))
      .filter((p) => p.length === 2 && p[0] && parseNum(p[1]) !== null).map(([t, v]) => [t, parseNum(v)]);
    if (ask && items.length >= 3) out.push({ ask, sort: sort || "von der größten zur kleinsten Zahl", unit: unit || "", items });
  }
  return out;
}

// Wert mit Einheit für die Anzeige: „8.849 m“, „3,7 Mio. Einwohner“, bei „Jahr“ ohne Tausenderpunkt.
function valueText(v, unit) {
  if (unit === "Jahr") return String(v);
  return v.toLocaleString("de-DE", { maximumFractionDigits: 3 }) + (unit ? " " + unit : "");
}
