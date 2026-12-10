/* Auswahl über das Codewort (siehe wordCode): 3. Ziffer 0 = Standardsatz, 1 = eigene Datei, weitere Ziffern = Anzahl;
   ohne Angabe defaultCount aus dem Standardsatz. Liefert { own, count } oder einen Fehlertext.
   Gemeinsam genutzt von allen Spielen mit Fragen-, Begriffs- oder Paarsätzen.
   stdLen/ownLen: Anzahl der Einträge im Standard- bzw. eigenen Satz;
   noun/ownFile: nur für die Fehlermeldung („Fragen“, „quiz_eigene.txt“ …). */
function wordSource(word, stdLen, ownLen, defaultCount, noun, ownFile) {
  const code = wordCode(word);
  // Nur 0 und 1 sind als Satz erlaubt; alles andere ist vermutlich ein Tippfehler.
  if (code.set !== null && code.set > 1) return "Das Codewort passt nicht zu diesem Spiel – bitte prüfen.";
  const own = code.set === 1, count = code.count ?? defaultCount, len = own ? ownLen : stdLen;
  if (own && !len) return "Für eigene " + noun + " fehlt der Inhalt von " + ownFile + ".";
  if (count < 1 || count > len) return "Es gibt 1 bis " + len + (own ? " eigene " : " Standard-") + noun + " – bitte das Codewort prüfen.";
  return { own, count };
}

// Kürzel eines eigenen Satzes: ändert sich mit dem Inhalt, damit verschiedene Fassungen getrennt gewertet werden.
// Beispiel „Datei 3KQ7“ – steht in der Ergebniszeile; wer eine andere
// Fassung der Datei hatte, landet auf der Prüfseite in einer eigenen Gruppe.
function contentTag(list) { return "Datei " + cyrb53(JSON.stringify(list)).toString(36).toUpperCase().slice(-4); }