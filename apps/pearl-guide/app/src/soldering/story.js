import { buildTimeline } from '../director.js';
import { preparation, firstJoint, signals, controller, roadTop, mount, testing } from './crossing-story.js';

export const GUIDE = {
  slug: 'soldering',
  title: 'Светофор',
  summary: 'Собери перекрёсток с четырьмя светофорами и цифровым отсчётом.',
  section: 'Сборка',
  lede: 'Главы 2 и 3 пройди на одной стойке от R1 до светодиодов. Повтори для второй, третьей и четвёртой. Затем переходи к большой плате.',
};

export const CHAPTERS = [preparation, firstJoint, signals, controller, roadTop, mount, testing];
export const buildSolderTimeline = () => buildTimeline(CHAPTERS);
