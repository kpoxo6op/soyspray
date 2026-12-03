import { frames, notes } from './story.js';
import * as english from './english.js';

export function edition(language) {
  if (language === 'ru') return { frames, notes };
  return {
    frames: frames.map((frame) => ({
      ...frame,
      ...english.scenes[frame.id],
      section: english.sections[frame.section]
    })),
    notes: english.notes
  };
}
