// Gehosteter Server (payload.remote): Knöpfe, die ein Werkzeug rufen oder per Folge-Satz
// voraussetzen, erscheinen nur, wenn der Server dieses Werkzeug registriert hat. Die Liste
// steht im Payload (remoteTools), sobald der Betreiber mehr als generate_molecule ausliefert
// (CHEMPANE_REMOTE_TOOLS); ohne Liste gibt es dort kein weiteres Werkzeug. Lokal: alle.

/** Kann das Panel dieses Werkzeug am Server des Payloads erwarten? */
export function canUseTool(data, name) {
  if (!data?.remote) return true;
  return Array.isArray(data.remoteTools) && data.remoteTools.includes(name);
}
