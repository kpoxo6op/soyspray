// Front, profile and rear views share one floor and eye line.
const front =
    'M-10 43 Q-10 51 -24 53 Q-33 54 -34 68 L-39 109 -42 144 Q-39 158 -35 150 L-31 136 -24 88 -20 115 Q-27 141 -19 178 L-20 207 -15 250 -22 259 Q-21 264 -8 261 L-6 251 -4 201 0 146 4 201 6 251 8 261 Q21 264 22 259 L15 250 20 207 19 178 Q27 141 20 115 L24 88 31 136 35 150 Q39 158 42 144 L39 109 34 68 Q33 54 24 53 Q10 51 10 43 L14 31 Q17 10 0 10 Q-17 10 -14 31 Z'
const side =
    'M-11 40 Q-18 14 -2 11 Q14 8 15 26 L20 34 16 35 15 44 6 45 Q5 52 14 60 Q22 75 16 94 L18 125 11 182 12 197 4 245 9 252 24 258 23 262 -6 262 -5 244 Q-17 216 -9 186 L-19 148 Q-23 136 -15 117 L-18 84 Q-21 62 -11 48 Z'
export const plate = `<figure><svg role="img" aria-label="Framing example with head and feet inside the frame and eyes level across three views" viewBox="0 0 480 324">
<defs><pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M24 0H0V24" fill="none" stroke="#383129"/></pattern></defs>
<path fill="#1a1714" d="M0 0H480V324H0Z"/><path fill="url(#grid)" d="M0 0H480V324H0Z"/>
<g stroke="#eeb268" fill="none"><path d="M14 36V14H36 M444 14H466V36 M14 288V310H36 M444 310H466V288"/><path d="M20 287H460 M20 52H460" stroke-dasharray="4 5"/></g>
${[0, 1, 2].map((i) => `<g transform="translate(${88 + i * 152} 25)" stroke="#ead9be" stroke-width="1.3" fill="#514739"><path d="${i === 1 ? side : front}"/><path fill="none" stroke="#c2af94" d="${['M-11 49L0 56 11 49M-7 28h4m6 0h4M-18 115Q0 123 18 115', 'M-10 74Q-10 54 2 65L5 108 10 145Q8 158 3 147L-5 111Z M1 31q-6 -6 -3 4', 'M0 47V116 M-21 63L-9 77 -5 61 M21 63L9 77 5 61 M-14 124Q0 119 14 124'][i]}"/></g>`).join('')}
</svg><figcaption><span>01 Front</span><span>02 Side</span><span>03 Back</span></figcaption></figure>`
