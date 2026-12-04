// Explicit language URLs take precedence over the saved choice. Original URLs keep their first-visit defaults.
const preference = 'explain.lang';
export function languageAt(url, fallback) {
  const explicit = url.pathname.match(/^\/(ru|en)\//)?.[1];
  if (explicit) return explicit;
  try {
    const saved = localStorage.getItem(preference);
    if (saved === 'ru' || saved === 'en') return saved;
  } catch {
    /* The link works even when storage is unavailable. */
  }
  return fallback;
}
export function remember(language) {
  try {
    localStorage.setItem(preference, language);
  } catch {
    /* Private browsing. */
  }
}
export function localeUrl(language, url = new URL(location.href)) {
  const path = url.pathname.replace(/^\/(en|ru)(?=\/)/, '');
  return '/' + language + path + url.search + url.hash;
}
export function tr(ru, en) {
  return document.documentElement.lang === 'en' ? en : ru;
}
