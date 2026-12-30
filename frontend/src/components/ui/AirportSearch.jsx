import { useState, useRef, useEffect, useCallback } from 'react'
import { Search, X, Loader2, TrainFront, Bus, MapPin, Plane } from 'lucide-react'
import { useTranslation } from 'react-i18next'

// A leading icon for ground-transport result kinds, to set them apart from
// airports once stations appear in the dropdown. Airports (the IATA badge
// already names them) and kind-less rows from an older backend show no icon,
// so an airport-only dropdown looks exactly as it does today.
const KIND_ICON = { rail: TrainFront, bus: Bus }

// The form value for a picked city row: the town, verbatim, with its country
// so it resolves unambiguously ("Hoi An, Vietnam"). This city — never a code —
// is what the backend searches for every content section; the town's nearest
// airport/station is derived server-side for flights/transport only.
const cityValue = (row) => (row.country ? `${row.name}, ${row.country}` : row.name)
const rowKey = (row) =>
  row.kind === 'city'
    ? `city:${row.id ?? `${row.name}:${row.country_code || ''}`}` // geonameid; same-named towns never collide
    : row.iata_code

export default function AirportSearch({ label, value, onChange, placeholder, required = false }) {
  const { t } = useTranslation('search')
  const [displayText, setDisplayText] = useState(value || '')
  const [results, setResults] = useState([])
  const [isOpen, setIsOpen] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const [highlightIdx, setHighlightIdx] = useState(-1)
  const debounceRef = useRef(null)
  const containerRef = useRef(null)
  const inputRef = useRef(null)
  // Last value this component emitted. After a dropdown pick the display is
  // a friendly label while the value is just the IATA code, so only values
  // that came from outside (cleared, or loaded e.g. from a recent search)
  // may replace the display text.
  const emittedRef = useRef(value)

  const emit = (v) => {
    emittedRef.current = v
    onChange(v)
  }

  useEffect(() => {
    if (value === emittedRef.current) return
    emittedRef.current = value
    setDisplayText(value || '')
  }, [value])

  const doSearch = useCallback(async (q) => {
    if (q.length < 2) { setResults([]); setIsOpen(false); return }
    setIsLoading(true)
    try {
      // include=places asks the backend for selectable city/town rows so an
      // airport-less town (Hoi An) is pickable; an older backend ignores the
      // param and returns airport-only rows, so the dropdown degrades cleanly.
      const res = await fetch(`/api/airports/search?q=${encodeURIComponent(q)}&limit=10&include=places`)
      const data = await res.json()
      setResults(Array.isArray(data) ? data : [])
      setIsOpen(Array.isArray(data) && data.length > 0)
      setHighlightIdx(-1)
    } catch { setResults([]) }
    finally { setIsLoading(false) }
  }, [])

  const handleChange = (e) => {
    const q = e.target.value
    setDisplayText(q)
    emit(q)               // store raw text until a dropdown item is picked
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => doSearch(q), 300)
  }

  const handleSelect = (row) => {
    if (row.kind === 'city') {
      // A town/city: store the city itself so content searches it; the
      // backend derives the nearest airport/station for transport.
      const city = cityValue(row)
      setDisplayText(city)
      emit(city)
    } else {
      const label = `${row.iata_code} — ${row.city}, ${row.country}`
      setDisplayText(label)
      emit(row.iata_code)   // an explicit airport pick still stores the code
    }
    setResults([]); setIsOpen(false)
    inputRef.current?.blur()
  }

  const handleClear = () => {
    setDisplayText(''); emit(''); setResults([]); setIsOpen(false)
    inputRef.current?.focus()
  }

  const handleKeyDown = (e) => {
    if (!isOpen || !results.length) return
    if (e.key === 'ArrowDown') { e.preventDefault(); setHighlightIdx(i => Math.min(i + 1, results.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setHighlightIdx(i => Math.max(i - 1, 0)) }
    else if (e.key === 'Enter' && highlightIdx >= 0) { e.preventDefault(); handleSelect(results[highlightIdx]) }
    else if (e.key === 'Escape') { setIsOpen(false) }
  }

  // Close on outside click
  useEffect(() => {
    const h = (e) => { if (containerRef.current && !containerRef.current.contains(e.target)) setIsOpen(false) }
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [])

  return (
    <div ref={containerRef} className="relative">
      {label && (
        <label className="block text-sm font-medium text-gray-700 mb-1">
          {label}{required && <span className="text-red-500 ml-0.5">*</span>}
        </label>
      )}
      <div className="relative">
        <input data-tid="search.airport-input"
          ref={inputRef}
          type="text"
          value={displayText}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          onFocus={() => results.length > 0 && setIsOpen(true)}
          placeholder={placeholder ?? t('airport.placeholder')}
          required={required}
          autoComplete="off"
          className="w-full px-3 py-2.5 pl-9 pr-8 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-400 focus:border-teal-400 transition-colors text-sm bg-white"
        />
        <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none" />
        <div className="absolute right-2.5 top-1/2 -translate-y-1/2">
          {isLoading
            ? <Loader2 size={14} className="text-gray-400 animate-spin" />
            : displayText
              ? <button type="button" onClick={handleClear} aria-label={t('airport.clear')} data-tid="search.airport-clear" className="text-gray-400 hover:text-gray-600 transition-colors"><X size={14} /></button>
              : null}
        </div>
      </div>

      {isOpen && results.length > 0 && (
        <ul className="absolute z-50 w-full mt-1 bg-white border border-gray-200 rounded-xl shadow-2xl overflow-hidden max-h-72 overflow-y-auto divide-y divide-gray-50">
          {results.map((row, idx) => {
            const KindIcon = KIND_ICON[row.kind]
            if (row.kind === 'city') {
              // A selectable town/city: no IATA badge; a place marker, the
              // town name, its region/country, and its nearest airport as a
              // hint (that airport is used only for flights/transport).
              const near = Array.isArray(row.airports) ? row.airports[0] : null
              const where = [row.admin1, row.country].filter(Boolean).join(' · ')
              return (
                <li key={rowKey(row)}>
                  <button
                    type="button" data-tid="search.airport-option"
                    onMouseDown={(e) => { e.preventDefault(); handleSelect(row) }}
                    className={`w-full flex items-center gap-3 px-4 py-2.5 text-left transition-colors ${idx === highlightIdx ? 'bg-teal-50' : 'hover:bg-gray-50'}`}
                  >
                    <MapPin className="w-4 h-4 shrink-0 text-teal-600" aria-hidden="true" />
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-gray-900 truncate">{row.name}</p>
                      <p className="text-xs text-gray-500 flex items-center gap-1 truncate">
                        <span className="truncate">{where}</span>
                        {near && (
                          <span className="inline-flex items-center gap-0.5 text-gray-400">
                            <Plane className="w-3 h-3" aria-hidden="true" />{near}
                          </span>
                        )}
                      </p>
                    </div>
                  </button>
                </li>
              )
            }
            return (
            <li key={rowKey(row)}>
              <button
                type="button" data-tid="search.airport-option"
                onMouseDown={(e) => { e.preventDefault(); handleSelect(row) }}
                className={`w-full flex items-center gap-3 px-4 py-2.5 text-left transition-colors ${idx === highlightIdx ? 'bg-teal-50' : 'hover:bg-gray-50'}`}
              >
                {KindIcon && <KindIcon className="w-4 h-4 shrink-0 text-gray-400" aria-hidden="true" />}
                <span className="w-11 shrink-0 text-xs font-bold text-teal-700 bg-teal-50 border border-teal-200 rounded-md px-1.5 py-0.5 text-center">
                  {row.iata_code}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium text-gray-900 truncate">{row.name}</p>
                  <p className="text-xs text-gray-500">{row.city} · {row.country}</p>
                </div>
              </button>
            </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
