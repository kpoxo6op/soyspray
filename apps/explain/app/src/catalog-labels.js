export function chapterCount(n, lang) {
  if (lang === 'en') return n + (n === 1 ? ' chapter' : ' chapters');
  const form = new Intl.PluralRules('ru').select(n);
  return n + ' ' + { one: 'глава', few: 'главы', many: 'глав', other: 'главы' }[form];
}
export function progress(done, total, lang) {
  return done + (lang === 'ru' ? ' из ' : ' of ') + total;
}
export const catalogLabels = {
  en: {
    title: 'Soyspray explainers',
    lede: 'Guides to things built and run at home. Open a guide, or find a chapter and start the guide there. Ticks stay in this browser.',
    guides: 'Guides',
    guide: 'Guide',
    chapterList: 'Chapters',
    open: 'Open',
    done: 'Done',
    all: 'All',
    find: 'Find a chapter',
    example: 'crimp, solder, node-1',
    clear: 'Clear search',
    hide: 'Hide done',
    empty: 'No chapter matches. Clear the search or pick All.',
    self: 'Self-paced',
    minutes: 'min of 3D',
    completed: 'Completed',
    short: {
      assembly: 'Soyrack',
      crimping: 'Crimping',
      pearl: 'Pearl',
      soldering: 'Soldering',
      rsa: 'RSA',
      openshift: 'OpenShift',
      network: 'Network',
      'four-d': '4D'
    }
  },
  ru: {
    title: 'Гиды Soyspray',
    lede: 'Гиды по домашним проектам. Открой гид целиком или начни с нужной главы. Отметки о прочитанном сохраняются в этом браузере.',
    guides: 'Гиды',
    guide: 'Гид',
    chapterList: 'Главы',
    open: 'Открыть',
    done: 'Пройдено',
    all: 'Все',
    find: 'Найти главу',
    example: 'обжим, пайка, node-1',
    clear: 'Очистить поиск',
    hide: 'Скрыть пройденные',
    empty: 'Таких глав нет. Очисти поиск или выбери «Все».',
    self: 'В своём темпе',
    minutes: 'мин в 3D',
    completed: 'Пройдено',
    short: {
      assembly: 'Стойка',
      crimping: 'Обжим',
      pearl: 'Pearl',
      soldering: 'Пайка',
      rsa: 'RSA',
      openshift: 'OpenShift',
      network: 'Сеть',
      'four-d': '4D'
    }
  }
};
