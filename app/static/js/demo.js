// Datos de ejemplo para ver la pantalla sin LobbyPMS. Los precios son inventados.

const DAY_MS = 86_400_000;
const CHILD_PER_NIGHT = 100_000;
const PET_PER_STAY = 60_000;

function cabin(name, rate, nights, payingChildren, pets) {
  const lodging = rate * nights;
  const children = payingChildren * CHILD_PER_NIGHT * nights;
  const petsCharge = pets * PET_PER_STAY;
  return {
    name,
    lodging_total: lodging,
    children_charge: children,
    pets_charge: petsCharge,
    total_final: lodging + children + petsCharge,
  };
}

export async function demoCotizar(body) {
  const started = performance.now();
  const nights = Math.max(1, Math.round((new Date(body.check_out) - new Date(body.check_in)) / DAY_MS));
  const payingChildren = body.child_ages.filter((age) => age >= 5).length;
  const pets = Number(body.pet_count);

  const data = {
    ok: true,
    nights,
    adults_priced: Number(body.adults),
    available_cabins: [
      cabin("Black Forest", 400_000, nights, payingChildren, pets),
      cabin("Rose Dinasty", 420_000, nights, payingChildren, pets),
      cabin("Brown Lotus", 380_000, nights, payingChildren, pets),
    ],
    unavailable_cabins: ["Yellow Radiant", "Blue Haven"],
  };
  return { data, status: 200, ms: Math.round(performance.now() - started) };
}
