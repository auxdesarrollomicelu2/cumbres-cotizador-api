// Punto de entrada: conecta el formulario con la API y la vista.
import { cotizar } from "./api.js";
import { demoCotizar } from "./demo.js";
import { toIsoDate } from "./format.js";
import { renderAges, renderResult, setLoading } from "./view.js";

const $ = (id) => document.getElementById(id);
const SECRET_KEY = "secret";

function initForm() {
  const checkIn = new Date();
  checkIn.setDate(checkIn.getDate() + 1);
  const checkOut = new Date(checkIn);
  checkOut.setDate(checkOut.getDate() + 2);

  $("check_in").value = toIsoDate(checkIn);
  $("check_out").value = toIsoDate(checkOut);
  $("check_in").min = toIsoDate(new Date());
  $("secret").value = sessionStorage.getItem(SECRET_KEY) ?? "";

  $("children").addEventListener("input", () => {
    renderAges(Math.max(0, parseInt($("children").value || "0", 10)));
  });
  $("form").addEventListener("submit", onSubmit);
}

/** Lee el formulario con el mismo formato que envía GHL (números como texto). */
function readRequest() {
  return {
    check_in: $("check_in").value,
    check_out: $("check_out").value,
    adults: $("adults").value,
    children: $("children").value || "0",
    child_ages: [...document.querySelectorAll(".age")].map((input) => Number(input.value)),
    pet_count: $("pet_count").value || "0",
  };
}

async function onSubmit(event) {
  event.preventDefault();
  const request = readRequest();
  const secret = $("secret").value;
  sessionStorage.setItem(SECRET_KEY, secret);

  setLoading(true);
  try {
    const result = $("demo").checked ? await demoCotizar(request) : await cotizar(request, secret);
    renderResult(result, request);
  } finally {
    setLoading(false);
  }
}

initForm();
