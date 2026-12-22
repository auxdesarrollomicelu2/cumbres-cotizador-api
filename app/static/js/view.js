// Vista: solo lee y escribe el DOM. No hace llamadas a la red.
import { cop, esc } from "./format.js";

const $ = (id) => document.getElementById(id);

/** Un campo de edad por cada niño, conservando lo ya escrito. */
export function renderAges(count) {
  const previous = [...document.querySelectorAll(".age")].map((input) => input.value);
  $("ages").innerHTML = Array.from({ length: count }, (_, i) =>
    `<input type="number" class="age" min="0" max="17" placeholder="Niño ${i + 1}" value="${esc(previous[i] ?? "")}" required>`
  ).join("");
  $("agesWrap").hidden = count === 0;
}

export function setLoading(loading) {
  const button = $("go");
  button.disabled = loading;
  button.textContent = loading ? "Consultando…" : "Cotizar";
}

const cabinCard = (c) => `
  <div class="cabin">
    <div class="top"><span class="name">${esc(c.name)}</span><span class="total">${cop(c.total_final)}</span></div>
    <dl>
      <dt>Hospedaje</dt><dd>${cop(c.lodging_total)}</dd>
      ${c.children_charge ? `<dt>Niños (5+ años)</dt><dd>${cop(c.children_charge)}</dd>` : ""}
      ${c.pets_charge ? `<dt>Mascotas</dt><dd>${cop(c.pets_charge)}</dd>` : ""}
    </dl>
  </div>`;

const tags = (names) => names.map((n) => `<span class="tag">${esc(n)}</span>`).join("");

const shortDate = (iso) => iso.slice(5).split("-").reverse().join("/"); // 2026-12-24 -> 24/12

/** Cabañas no disponibles con su motivo. Si el servidor no trae detalles, cae a los nombres. */
function unavailableBlock(data) {
  const details = data.unavailable_details ?? [];
  if (!details.length) return `<p class="muted">No disponibles:</p>${tags(data.unavailable_cabins ?? [])}`;
  const rows = details.map((d) => {
    const nights = d.nights?.length ? ` (${d.nights.map(shortDate).join(", ")})` : "";
    return `<li><b>${esc(d.name)}</b>: ${esc(d.message)}${esc(nights)}</li>`;
  });
  return `<p class="muted">No disponibles:</p><ul class="reasons">${rows.join("")}</ul>`;
}

function renderQuote(data, request) {
  const available = data.available_cabins ?? [];
  const unavailable = data.unavailable_cabins ?? [];
  const advisor = data.advisor_cabins ?? [];

  let html = `<p class="summary"><b>${data.nights}</b> noche(s) · tarifa para <b>${data.adults_priced}</b> adulto(s) · ${esc(request.check_in)} → ${esc(request.check_out)}</p>`;
  if (!available.length) {
    html += `<div class="box warn">No hay cabañas disponibles para esas fechas y composición.</div>`;
  }
  html += available.map(cabinCard).join("");
  if (advisor.length) {
    html += `<div class="box warn"><b>Consultar con asesor</b><br>${esc(data.advisor_message ?? "")}<br>${tags(advisor)}</div>`;
  }
  if (unavailable.length) html += unavailableBlock(data);
  return html;
}

const renderError = (data) =>
  `<div class="box err"><b>${esc(data.error ?? "ERROR")}</b><br>${esc(data.message ?? "")}</div>`;

export function renderResult({ data, ms }, request) {
  const body = data.ok ? renderQuote(data, request) : renderError(data);
  $("out").innerHTML =
    `<h2>Resultado</h2>${body}` +
    `<details><summary>JSON crudo (${ms} ms)</summary><pre>${esc(JSON.stringify(data, null, 2))}</pre></details>`;
}
