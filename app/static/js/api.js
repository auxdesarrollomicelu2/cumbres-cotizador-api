// Cliente HTTP de la API. Es la única capa que habla con el servidor.
// Siempre devuelve el mismo formato: { data, status, ms }, donde `data` ya viene
// normalizado ({ ok: false, error, message } cuando algo falla). Nunca lanza.

const TIMEOUT_MS = 30_000;

const failure = (error, message, status = 0) => ({
  data: { ok: false, error, message, available_cabins: [], unavailable_cabins: [] },
  status,
});

async function post(path, body, secret) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Secret": secret },
      body: JSON.stringify(body),
      signal: controller.signal,
    });

    if (res.status === 401) {
      return failure("UNAUTHORIZED", "Clave X-Secret incorrecta o no configurada en el servidor.", 401);
    }

    let data;
    try {
      data = await res.json();
    } catch {
      return failure("INVALID_RESPONSE", `El servidor respondió ${res.status} sin un JSON válido.`, res.status);
    }
    return { data, status: res.status };
  } catch (err) {
    if (err.name === "AbortError") {
      return failure("TIMEOUT", `El servicio no respondió en ${TIMEOUT_MS / 1000} s.`);
    }
    return failure("NETWORK", "No se pudo contactar al servicio. ¿Está corriendo?");
  } finally {
    clearTimeout(timer);
  }
}

/** POST /cotizar */
export async function cotizar(body, secret) {
  const started = performance.now();
  const result = await post("/cotizar", body, secret);
  return { ...result, ms: Math.round(performance.now() - started) };
}
