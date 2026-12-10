// Wortlisten (src/data/woerter.txt): Wörter durch Leerzeichen oder Kommas getrennt, # am Anfang = Kommentar.
// Gemeinsam genutzt von Wortleiter und Buchstabensalat (per include in build.py).
// Liefert die Wörter in Großbuchstaben, ß als SS, ohne Doppelte.
function parseWordList(text) {
  const out = new Set();
  for (const line of text.split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("#"))) {
    for (const w of line.split(/[\s,]+/)) if (w) out.add(w.toUpperCase().replace(/ß/g, "SS"));
  }
  return [...out];
}

// Unterscheiden sich zwei gleich lange Wörter an genau einer Stelle?
function oneApart(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i] && ++diff > 1) return false;
  return diff === 1;
}