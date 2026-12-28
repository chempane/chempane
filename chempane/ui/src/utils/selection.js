// Reine Teile des Auswahl-Bausteins (components/Selection.jsx, W22).

export const NOTE_MAX = 40; // wie LABEL_MAX der Panel-Werkzeuge

/** Eigene Beschriftung für den Satz an Claude: in Anführungszeichen, ohne Zeilenumbruch. */
export const cleanNote = (text) => String(text || "").replace(/["\s]+/g, " ").trim().slice(0, NOTE_MAX);

/** Umschalten in einer Auswahlliste; Neues kommt ans Ende. */
export const toggled = (list, id) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

/** Anhang im Satz: „ I labelled it "active site".“ */
export const noteSentence = (note, many = false) => (cleanNote(note) ? ` I labelled ${many ? "them" : "it"} "${cleanNote(note)}".` : "");
