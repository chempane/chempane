// Gemeinsame Umgebung der Browser-Tests. Der Server läuft mit Wegwerf-HOME, damit er den Ordner des
// Nutzers nicht füllt. Ohne eigenen Cache-Ordner baut matplotlib darin bei jedem Start seinen
// Schriftcache neu: macOS durchsucht dafür alle Schriften (system_profiler), unter Last länger als
// die Startfrist (28.12.2026: vier rote Schritte). Der Cache des Rechners wird deshalb geteilt.
import { homedir } from "node:os";
import { join } from "node:path";

export const MPL_CACHE = { MPLCONFIGDIR: process.env.MPLCONFIGDIR || join(homedir(), ".matplotlib") };
