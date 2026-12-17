// Utilidades de formato. Sin acceso al DOM ni a la red.

const copFormatter = new Intl.NumberFormat("es-CO", {
  style: "currency",
  currency: "COP",
  maximumFractionDigits: 0,
});

export const cop = (n) => copFormatter.format(n);

const HTML_ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

/** Escapa texto para insertarlo en HTML (todo dato del servidor pasa por aquí). */
export const esc = (value) => String(value).replace(/[&<>"']/g, (c) => HTML_ESCAPES[c]);

export const toIsoDate = (date) => date.toISOString().slice(0, 10);
