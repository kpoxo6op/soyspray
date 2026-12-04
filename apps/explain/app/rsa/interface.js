export const ui = {
  ru: {
    title: 'Один байт через HTTPS · RSA · Explain',
    home: '← Все гайды',
    scenes: 'Сцены',
    controls: 'Управление сценой',
    previous: 'Предыдущая сцена',
    next: 'Дальше →',
    close: 'Закрыть',
    auto: 'Переходить дальше автоматически',
    more: 'Подробнее об этой сцене',
    noscript: 'Для анимации включи JavaScript.',
    other: 'en',
    switchLabel: 'Read in English'
  },
  en: {
    title: 'One byte over HTTPS · RSA · Explain',
    home: '← All guides',
    scenes: 'Scenes',
    controls: 'Scene controls',
    previous: 'Previous scene',
    next: 'Next →',
    close: 'Close',
    auto: 'Advance automatically',
    more: 'More about this scene',
    noscript: 'Enable JavaScript to see the animation.',
    other: 'ru',
    switchLabel: 'Читать по-русски'
  }
};

export function renderShell(template, lang) {
  const values = { ...ui[lang], lang, switchText: ui[lang].other.toUpperCase() };
  return template.replace(/\{\{(\w+)\}\}/g, (_, key) => values[key]);
}
