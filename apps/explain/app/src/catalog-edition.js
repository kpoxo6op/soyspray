import { edition } from '../rsa/edition.js';
import { englishLessons } from '../openshift/lessons-en.js';
import { readFileSync } from 'node:fs';

// Catalog pages are generated at build time. Existing guide ids, hashes and progress keys are shared.
export function catalogEdition(guides, lang) {
  const words = JSON.parse(readFileSync(new URL('../data/catalog-' + lang + '.json', import.meta.url)));
  const translate = (value) => words[value] ?? value;
  return guides.map((guide) => {
    if (guide.slug === 'openshift' && lang === 'en') {
      return {...guide, summary: 'Follow one workload through a cluster, from scheduling to a verified update.',
        chapters: englishLessons.map(({ id, title }) => ({ id, title, section: 'OpenShift' }))};
    }
    if (guide.slug === 'rsa') {
      const frames = edition(lang).frames;
      return {
        ...guide,
        path: '/' + lang + '/rsa/',
        title: lang === 'ru' ? guide.title : 'RSA in HTTPS',
        summary:
          lang === 'ru'
            ? guide.summary
            : 'Follow one byte to the server and back. See how certificates, signatures and traffic keys protect the trip.',
        chapters: frames.map(({ id, section, title }) => ({ id, section, title }))
      };
    }
    return {
      ...guide,
      title: translate(guide.title),
      summary: translate(guide.summary),
      chapters: guide.chapters.map((c) => ({
        ...c,
        section: translate(c.section),
        title: translate(c.title),
        goal: translate(c.goal)
      }))
    };
  });
}
