import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { BedDouble, CalendarDays, Info, Landmark, Sparkles, Ticket } from 'lucide-react'
import { buildIllustration, heroImageOf } from '../../utils/illustration'

// Hero / preview image for result cards and detail modals (C5, item #7).
//
// A REAL image (item.image.url, http(s) only) is shown lazily with a shimmer
// while it loads, a subtle hover zoom (skipped under prefers-reduced-motion)
// and a credit line when the source asks for one (Wikimedia: attribution +
// licence). Without a usable image — none, an unsafe URL, or one that fails
// to load — a generated, clearly labelled ILLUSTRATION is shown instead:
// abstract, deterministic (utils/illustration.js), never posing as a photo.

const ICONS = {
  hotel: BedDouble,
  activity: Ticket,
  place: Landmark,
  event: CalendarDays,
  generic: Sparkles,
}

const SIZES = {
  card: { aspect: 'aspect-[16/9]', radius: 'rounded-lg', icon: 22, badge: 'w-12 h-12', initials: 'text-sm' },
  modal: { aspect: 'aspect-[21/9]', radius: 'rounded-xl', icon: 30, badge: 'w-16 h-16', initials: 'text-base' },
}

const stop = (e) => e.stopPropagation()

function Pattern({ id, kind }) {
  // Small repeating pattern drawn in white at low opacity.
  const common = { id, patternUnits: 'userSpaceOnUse' }
  if (kind === 'grid') {
    return (
      <pattern {...common} width="16" height="16">
        <path d="M16 0H0V16" fill="none" stroke="#fff" strokeWidth="0.6" />
      </pattern>
    )
  }
  if (kind === 'diagonal') {
    return (
      <pattern {...common} width="10" height="10" patternTransform="rotate(45)">
        <line x1="0" y1="0" x2="0" y2="10" stroke="#fff" strokeWidth="1.2" />
      </pattern>
    )
  }
  if (kind === 'waves') {
    return (
      <pattern {...common} width="24" height="12">
        <path d="M0 6 Q6 0 12 6 T24 6" fill="none" stroke="#fff" strokeWidth="0.9" />
      </pattern>
    )
  }
  return (
    <pattern {...common} width="12" height="12">
      <circle cx="2" cy="2" r="1.1" fill="#fff" />
    </pattern>
  )
}

function Illustration({ spec, sizing, className }) {
  const { t } = useTranslation('results')
  const uid = useId().replace(/[^a-zA-Z0-9_-]/g, '')
  const gradId = `ih-g-${uid}`
  const glowId = `ih-r-${uid}`
  const patId = `ih-p-${uid}`
  const Icon = ICONS[spec.category] || Sparkles
  return (
    <div
      role="img"
      aria-label={t('itemHero.illustrationAria')}
      data-testid="item-hero-illustration"
      data-category={spec.category}
      data-seed={spec.seed}
      className={`group/hero relative w-full overflow-hidden ${sizing.aspect} ${sizing.radius} bg-gray-200 ring-1 ring-black/5 dark:ring-[#ffffff]/10 ${className}`}
    >
      <svg
        className="absolute inset-0 h-full w-full motion-safe:transition-transform motion-safe:duration-700 motion-safe:group-hover/hero:scale-105"
        viewBox={`0 0 ${spec.width} ${spec.height}`}
        preserveAspectRatio="xMidYMid slice"
        aria-hidden="true"
        focusable="false"
      >
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="1" y2="1" gradientTransform={`rotate(${spec.angle - 135} 0.5 0.5)`}>
            <stop offset="0%" stopColor={spec.from} />
            <stop offset="100%" stopColor={spec.to} />
          </linearGradient>
          <radialGradient id={glowId} cx="0.78" cy="0.18" r="0.6">
            <stop offset="0%" stopColor={spec.glow} stopOpacity="0.45" />
            <stop offset="100%" stopColor={spec.glow} stopOpacity="0" />
          </radialGradient>
          <Pattern id={patId} kind={spec.pattern} />
        </defs>
        <rect width={spec.width} height={spec.height} fill={`url(#${gradId})`} />
        <rect width={spec.width} height={spec.height} fill={`url(#${glowId})`} />
        {spec.shapes.map((s, i) => (
          <circle key={i} cx={s.cx} cy={s.cy} r={s.r} fill="#fff" opacity={s.opacity} />
        ))}
        <rect width={spec.width} height={spec.height} fill={`url(#${patId})`} opacity="0.12" />
        <path d={spec.wave} fill="#000" opacity="0.14" />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center gap-1.5 text-[#ffffff]">
        <span className={`flex items-center justify-center rounded-full bg-[#ffffff]/20 ring-1 ring-[#ffffff]/40 backdrop-blur-sm shadow-lg ${sizing.badge}`}>
          <Icon size={sizing.icon} strokeWidth={1.75} aria-hidden="true" />
        </span>
        {spec.initials && (
          <span className={`font-semibold tracking-[0.2em] drop-shadow ${sizing.initials}`} aria-hidden="true">
            {spec.initials}
          </span>
        )}
      </div>
      <span
        aria-hidden="true"
        data-testid="item-hero-illustration-caption"
        className="absolute bottom-1.5 right-1.5 inline-flex items-center gap-1 rounded-full bg-black/40 px-1.5 py-0.5 text-[10px] font-medium leading-none text-[#ffffff]/95 backdrop-blur-sm"
      >
        <Sparkles size={9} aria-hidden="true" />
        {t('itemHero.illustration')}
      </span>
    </div>
  )
}

function Credit({ image }) {
  const { t } = useTranslation('results')
  const credit = [image.attribution, image.license].filter(Boolean).join(' · ')
  if (!credit) return null
  const text = t('itemHero.credit', { credit })
  const cls = 'absolute bottom-1.5 left-1.5 max-w-[calc(100%-0.75rem)] inline-flex items-center gap-1 truncate rounded bg-black/55 px-1.5 py-0.5 text-[10px] leading-tight text-[#ffffff]/95 backdrop-blur-sm'
  const content = (
    <>
      <Info size={10} className="shrink-0" aria-hidden="true" />
      <span className="truncate">{text}</span>
    </>
  )
  return image.pageUrl ? (
    <a
      href={image.pageUrl}
      target="_blank"
      rel="noopener noreferrer"
      onClick={stop}
      title={text}
      data-tid="item-hero.credit"
      data-testid="item-hero-credit"
      className={`${cls} hover:bg-black/70 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#ffffff]`}
    >
      {content}
    </a>
  ) : (
    <span title={text} data-testid="item-hero-credit" className={cls}>{content}</span>
  )
}

/**
 * Hero image for an item card or detail modal.
 *
 * @param {object}  props
 * @param {object}  props.item         result item; reads `image` ({url, alt, attribution, license, page_url})
 *                                     or a legacy `image_url`, and `name`/`title` for alt text and initials
 * @param {string}  props.category     'hotel(s)' | 'activit(y|ies)' | 'place(s)' / 'places_to_see' | 'event(s)'
 * @param {string}  [props.destination] trip destination: sets the illustration's palette family
 * @param {'card'|'modal'} [props.size='card']  16:9 on cards, 21:9 in modals
 * @param {string}  [props.className]  extra classes for the outer element (e.g. margins)
 */
export function ItemHero({ item, category, destination, size = 'card', className = '' }) {
  const { t } = useTranslation('results')
  const sizing = SIZES[size] || SIZES.card
  const image = useMemo(() => heroImageOf(item), [item])
  const name = item?.name || item?.title || ''
  const [failedUrl, setFailedUrl] = useState(null)
  const [loadedUrl, setLoadedUrl] = useState(null)
  const imgRef = useRef(null)
  const url = image?.url || null

  // A cached image can be complete before React's onLoad is wired up.
  useEffect(() => {
    const el = imgRef.current
    if (url && el?.complete && el.naturalWidth > 0) setLoadedUrl(url)
  }, [url])

  const spec = useMemo(
    () => buildIllustration({ category, destination, name }),
    [category, destination, name],
  )

  if (!url || failedUrl === url) {
    return <Illustration spec={spec} sizing={sizing} className={className} />
  }

  const loaded = loadedUrl === url
  const alt = image.alt || name || t('itemHero.photoAlt')
  return (
    <div
      data-testid="item-hero"
      data-source={image.source || undefined}
      aria-busy={loaded ? undefined : 'true'}
      className={`group/hero relative w-full overflow-hidden ${sizing.aspect} ${sizing.radius} bg-gray-100 ring-1 ring-black/5 dark:ring-[#ffffff]/10 ${className}`}
    >
      {!loaded && (
        <div
          data-testid="item-hero-skeleton"
          aria-hidden="true"
          className="absolute inset-0 animate-pulse motion-reduce:animate-none bg-gradient-to-r from-gray-200 via-gray-100 to-gray-200"
        />
      )}
      <img
        ref={imgRef}
        src={url}
        alt={alt}
        loading={size === 'modal' ? 'eager' : 'lazy'}
        decoding="async"
        referrerPolicy="no-referrer"
        draggable={false}
        onLoad={() => setLoadedUrl(url)}
        onError={() => setFailedUrl(url)}
        className={`absolute inset-0 h-full w-full object-cover transition-opacity duration-300 motion-safe:transition-[opacity,transform] motion-safe:duration-500 motion-safe:group-hover/hero:scale-105 ${loaded ? 'opacity-100' : 'opacity-0'}`}
      />
      <Credit image={image} />
    </div>
  )
}

export default ItemHero
