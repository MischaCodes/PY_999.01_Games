// Begriffsdateien: je Zeile „Thema: Begriff, Begriff, …“ (ohne Thema: „Allgemein“); # am Anfang = Kommentar.
// Gemeinsam genutzt von „Begriffe raten“ und „Wortsuche“ (per include in build.py).

// Begriff vereinheitlichen: Großbuchstaben, ß → SS, Leerraum zusammengefasst.
function normTerm(s) { return s.trim().toUpperCase().replace(/ß/g, "SS").replace(/\s+/g, " "); }

// Text einer Begriffsdatei → Liste von [Thema, Begriff]-Paaren.
function parseTermText(text) {
  const out = [];
  // Leere Zeilen und Kommentarzeilen (#) überspringen.
  for (const line of text.split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("#"))) {
    // Alles vor dem ersten „:“ ist das Thema, danach kommen die Begriffe, durch Kommas getrennt.
    const k = line.indexOf(":");
    const topic = k >= 0 ? line.slice(0, k).trim() : "Allgemein";
    for (const t of (k >= 0 ? line.slice(k + 1) : line).split(",")) {
      const term = normTerm(t);
      if (term) out.push([topic, term]);
    }
  }
  return out;
}