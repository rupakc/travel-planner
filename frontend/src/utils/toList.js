// Coerce an untrusted, possibly non-array value into a clean list of
// non-empty strings.
//
// AI agents sometimes emit a list-typed field (e.g. dietary, must_try,
// specialties, highlights) as a bare string, a number, or null instead of an
// array. Rendering code assumes an array and calls .join / .map / .slice on
// it, so a bare string used to crash the whole page ("x.join is not a
// function"). Normalise untrusted model lists through this helper so the UI
// never crashes on malformed output — never invent data, just reshape it.
export function asStringList(value) {
  const arr = Array.isArray(value) ? value : value == null ? [] : [value]
  return arr
    .map((v) => (typeof v === 'string' ? v.trim() : typeof v === 'number' ? String(v) : ''))
    .filter(Boolean)
}
