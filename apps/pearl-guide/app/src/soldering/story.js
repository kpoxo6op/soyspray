import { buildTimeline } from '../director.js';
import { preparation, firstJoint, signals, controller, roadTop, mount, testing } from './crossing-story.js';

export const GUIDE = {
  slug: 'soldering',
  title: 'Светофор',
  summary: 'Собери перекрёсток с четырьмя светофорами и цифровым отсчётом.',
  section: 'Сборка',
  lede: 'Начни с одной стойки. Затем собери плату перекрёстка, установи все четыре стойки и проверь смену огней.',
};

export const CHAPTERS = [preparation, firstJoint, signals, controller, roadTop, mount, testing];
export const buildSolderTimeline = () => buildTimeline(CHAPTERS);
