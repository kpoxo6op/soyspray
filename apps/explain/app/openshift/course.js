import { lessons } from './lessons.js';
import { englishLessons } from './lessons-en.js';
import { securityEn, securityRu } from './security.js';

export const sections = [
  { en: 'Capacity and cleanup', ru: 'Ресурсы и очистка', chapters: ['placement', 'telemetry', 'controller', 'autoscaling', 'storage', 'retirement', 'governance'] },
  { en: 'Vulnerabilities', ru: 'Уязвимости', chapters: ['inventory', 'findings', 'applicability', 'priority', 'platform-cve', 'config', 'remediation', 'patch', 'verification'] },
  { en: 'Change review', ru: 'Разбор изменений', chapters: ['decision'] }
];

const names = {
  placement: ['Where a pod fits', 'На какой ноде поместится pod'],
  telemetry: ['Reading a quiet workload', 'Когда работает тихий сервис'],
  controller: ['Tracing a workload to Git', 'Как найти исходный манифест'],
  autoscaling: ['CPU requests and autoscaling', 'Как HPA реагирует на CPU request'],
  storage: ['Reclaiming a persistent volume', 'Можно ли освободить диск'],
  retirement: ['Retiring a service safely', 'Как вывести сервис из работы'],
  governance: ['Keeping track of owners and capacity', 'Владельцы сервисов и учёт ресурсов'],
  inventory: ['Finding gaps in scanner coverage', 'Что пропустил сканер'],
  findings: ['Tracing an image vulnerability', 'Как проследить уязвимый образ'],
  applicability: ['Checking a CVE against the installed build', 'Затрагивает ли CVE нашу сборку'],
  priority: ['Which vulnerability comes first?', 'Какую уязвимость исправить первой'],
  'platform-cve': ['Updating an affected OpenShift release', 'Обновление уязвимого релиза OpenShift'],
  config: ['Checking an exposed endpoint', 'Проверка открытого endpoint'],
  remediation: ['Fixing an insecure Route', 'Исправление небезопасного Route'],
  patch: ['What a node update fixes', 'Что исправляет обновление ноды'],
  verification: ['Proving the exposure is gone', 'Как подтвердить устранение риска'],
  decision: ['Measuring the result', 'Как измерить результат']
};

export function course(lang) {
  const bank = lang === 'en' ? [...englishLessons, ...securityEn] : [...lessons, ...securityRu];
  return sections.flatMap(section => section.chapters.map(id => {
    const lesson = bank.find(item => item.id === id);
    if (!lesson) throw new Error('Missing chapter ' + id);
    return {...lesson, title: names[id][lang === 'en' ? 0 : 1], section};
  }));
}
