import { Trans, useTranslation } from 'react-i18next'
import { openPrivacyChoices } from '../ConsentPrompt'

const linkClass = 'underline hover:text-gray-600'

// Source names (GeoNames, OurAirports) and the licence name stay as they are
// in every language; the GeoNames credit is a CC BY 4.0 requirement.
const ExternalLink = ({ href, tid, children }) => (
  <a href={href} target="_blank" rel="noopener noreferrer" className={linkClass} data-tid={tid}>{children}</a>
)

// A crisp, colour-controlled red heart (an SVG mark, not an emoji, so it looks
// the same on every platform). It carries the word "love" for screen readers,
// so the line reads "Made with love in Berlin"; the gentle pulse is suppressed
// for anyone who prefers reduced motion.
const Heart = ({ label }) => (
  <svg
    viewBox="0 0 24 24"
    fill="currentColor"
    role="img"
    aria-label={label}
    data-tid="footer.heart"
    className="mx-1 inline-block h-3.5 w-3.5 align-[-0.15em] text-red-500 motion-safe:animate-pulse"
  >
    <path d="M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z" />
  </svg>
)

// Shown on every page (the signed-in layout, login, share, change password).
// "Privacy choices" reopens the consent sheet, so signed-out visitors can
// switch telemetry off too.
export default function AttributionFooter() {
  const { t } = useTranslation(['privacy', 'common'])
  return (
    <footer className="py-4 text-center text-xs text-gray-500 print:hidden">
      <p className="mb-1.5 font-medium tracking-wide text-gray-500" data-tid="footer.made-with">
        <Trans ns="common" i18nKey="footer.madeWith" components={{ heart: <Heart label={t('common:footer.heartAlt')} /> }} />
      </p>
      <p className="mb-1.5 text-gray-400" data-tid="footer.ai-disclaimer">{t('common:footer.aiDisclaimer')}</p>
      <Trans
        ns="common"
        i18nKey="footer.attribution"
        components={{
          geonames: <ExternalLink href="https://www.geonames.org/" tid="footer.geonames" />,
          licence: <ExternalLink href="https://creativecommons.org/licenses/by/4.0/" tid="footer.licence" />,
          ourairports: <ExternalLink href="https://ourairports.com/" tid="footer.ourairports" />,
        }}
      />
      <span aria-hidden="true"> · </span>
      <Trans
        ns="common"
        i18nKey="footer.flagCredit"
        components={{
          twemoji: <ExternalLink href="https://twemoji.twitter.com/" tid="footer.twemoji" />,
          licence: <ExternalLink href="https://creativecommons.org/licenses/by/4.0/" tid="footer.flagLicence" />,
        }}
      />
      <span aria-hidden="true"> · </span>
      <button type="button" onClick={openPrivacyChoices} className={linkClass} data-tid="privacy.choices">
        {t('choices')}
      </button>
    </footer>
  )
}
