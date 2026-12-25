import { useContext, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Info } from 'lucide-react'
import { heroImageOf } from '../../utils/illustration'
import { ItemPhotoContext } from './itemPhotoContext'

// Hero / preview image for result cards (C5, item #7 / batch 4 item 1).
//
// ItemHero shows a REAL image ONLY. `item.image.url` (http(s) only) is loaded
// lazily with a shimmer while it loads, a subtle hover zoom (skipped under
// prefers-reduced-motion) and a credit line when the source asks for one
// (Wikimedia: attribution + licence). A photo of the area instead of the item
// is labelled "Illustrative photo" and says what it shows.
//
// Every card should have a photo. When the item has none, or it doesn't load,
// ItemHero tries its `fallback_url` and then, inside an <ItemPhotoProvider>,
// asks the backend for another one (services/item_images.py), with a shimmer
// meanwhile. There is NO drawing / initials / placeholder: when even that finds
// nothing it renders NOTHING. Photos are never fabricated.

const SIZES = {
  card: { aspect: 'aspect-[16/9]', radius: 'rounded-lg' },
  modal: { aspect: 'aspect-[21/9]', radius: 'rounded-xl' },
}

const MAX_ASKS = 2

const stop = (e) => e.stopPropagation()

function Credit({ image }) {
  const { t } = useTranslation('results')
  const credit = [image.attribution, image.license].filter(Boolean).join(' · ')
  if (!credit) return null
  const text = t(image.depicts ? 'itemHero.illustrative' : 'itemHero.credit', { credit })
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
 * Hero image for an item card. Renders a real photo (with credit) or NOTHING.
 *
 * @param {object}  props
 * @param {object}  props.item         result item; reads `image` ({url, alt,
 *                                     attribution, license, page_url}) or a
 *                                     legacy `image_url`, and `name`/`title`
 *                                     for alt text
 * @param {string}  [props.category]   'hotel' | 'activity' | 'place' | 'event':
 *                                     what to ask the backend for
 * @param {string}  [props.destination] the trip's destination, for the same
 * @param {'card'|'modal'} [props.size='card']  16:9 on cards, 21:9 elsewhere
 * @param {string}  [props.className]  extra classes for the outer element
 * @returns {JSX.Element|null}         null when there is no usable real image
 */
export function ItemHero({ item, category, destination, size = 'card', className = '' }) {
  const { t } = useTranslation('results')
  const sizing = SIZES[size] || SIZES.card
  const photos = useContext(ItemPhotoContext)
  const own = useMemo(() => heroImageOf(item), [item])
  const name = item?.name || item?.title || ''
  const [failed, setFailed] = useState([])
  const [found, setFound] = useState(null) // { id, image }: the backend's answer
  const [loadedUrl, setLoadedUrl] = useState(null)
  const imgRef = useRef(null)

  const id = `${category}|${destination}|${name}`
  const answer = found?.id === id ? found : null
  // First address that still may load: the item's own photo, then the answer's
  const shown = [own, answer?.image]
    .filter(Boolean)
    .flatMap(i => [i.url, i.fallbackUrl].filter(Boolean).map(u => ({ image: i, url: u })))
    .find(s => !failed.includes(s.url))
  const image = shown?.image
  const url = shown?.url || null

  const canAsk = !!(photos && name && category)
  // Asked again when an answer doesn't load either, but not for ever
  const asks = answer?.asks || 0
  const wanted = canAsk && !url && asks < MAX_ASKS && (!answer || !!answer.image)
  const askNow = wanted && photos.ready
  useEffect(() => {
    if (!askNow) return undefined
    let live = true
    photos.request({ category, destination, item, failedUrls: failed }).then((img) => {
      if (live) setFound({ id, image: heroImageOf({ image: img }), asks: asks + 1 })
    })
    return () => { live = false }
    // `item` and `failed` are read when asking; only a new need asks again
  }, [askNow, id, asks, photos])

  // A cached image can be complete before React's onLoad is wired up.
  useEffect(() => {
    const el = imgRef.current
    if (url && el?.complete && el.naturalWidth > 0) setLoadedUrl(url)
  }, [url])

  // No photo to show and none on its way -> render nothing at all.
  if (!url && !wanted) return null

  const loaded = !!url && loadedUrl === url
  const alt = image?.alt || name || t('itemHero.photoAlt')
  return (
    <div
      data-testid="item-hero"
      data-source={image?.source || undefined}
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
      {url && <img
        key={url}
        ref={imgRef}
        src={url}
        alt={alt}
        loading={size === 'modal' ? 'eager' : 'lazy'}
        decoding="async"
        referrerPolicy="no-referrer"
        draggable={false}
        onLoad={() => setLoadedUrl(url)}
        onError={() => setFailed(f => [...f, url])}
        className={`absolute inset-0 h-full w-full object-cover transition-opacity duration-300 motion-safe:transition-[opacity,transform] motion-safe:duration-500 motion-safe:group-hover/hero:scale-105 ${loaded ? 'opacity-100' : 'opacity-0'}`}
      />}
      {image && <Credit image={image} />}
    </div>
  )
}

export default ItemHero
