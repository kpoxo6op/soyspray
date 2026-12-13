export function wiring(root) {
  const leads = [
    ['Orange · signal', 'D4 on the Muon is physical pin 33. It tells the motor which way to turn.'],
    ['Red · power', 'Run red to the positive terminal of the separate regulated 5 V supply.'],
    ['Brown · ground', 'Join brown to both supply minus and physical pin 34. The dot is one shared joint.'],
  ];
  root.innerHTML = `<figure><svg viewBox="0 0 500 275" role="img" aria-label="Servo signal to physical pin 33, servo power to separate five volt supply, ground joins pin 34 and supply negative.">
  <rect x="8" y="14" width="170" height="135" rx="9" fill="#183b37"/><g fill="white" font-size="15"><text x="23" y="40">Muon 524</text><text x="23" y="68">D4</text><text x="23" y="101">Ground</text><text x="23" y="134" font-size="12">USB-C PD · 9 V</text></g>
  <g fill="#fbebbe" font-size="15"><text x="111" y="68">33</text><text x="111" y="101">34</text></g>
  <rect x="8" y="175" width="170" height="84" rx="8" fill="#efe1c8"/><g font-size="16"><text x="24" y="223">5 V supply</text><text x="130" y="202">−</text><text x="130" y="242">+</text></g>
  <rect x="370" y="67" width="122" height="156" rx="9" fill="#2557a2"/>
  <g fill="#fff" font-size="14"><text x="392" y="99">SG90</text><text x="390" y="126">Signal</text><text x="390" y="162">Ground</text><text x="390" y="198">Power</text></g>
  <g fill="none" stroke-width="5" stroke-linecap="round" stroke-linejoin="round">
    <path data-line="0" d="M160 63H311V121H375" stroke="#d36b05"/>
    <path data-line="1" d="M160 237H318V193H375" stroke="#c32432"/>
    <path data-line="2" d="M160 96H242V197H160M242 157H375" stroke="#633f31"/>
  </g><circle data-line="2" cx="242" cy="157" r="7" fill="#633f31"/>
  </svg><figcaption>Connection diagram · Use the pin numbers. The drawing shows connections only.</figcaption></figure>
  <div class="choices">${leads.map(([label]) => '<button>' + label + '</button>').join('')}</div>
  <div class="answer" aria-live="polite">Choose a lead to trace its path. Tap again to see all three.</div>
  <figure><svg viewBox="0 0 484 135" role="img" aria-label="Two rows of twenty header pins. With pin one at the top left, signal on 33 sits above ground on 34.">
  <rect x="10" y="40" rx="6" width="464" height="54" fill="#173c34"/>
  ${Array.from({ length: 20 }, (_, i) => [0, 1].map((j) => `<circle cx="${24 + 23 * i}" cy="${55 + j * 24}" r="7" fill="${i === 16 ? (j ? '#bd8b6a' : '#ffab4d') : '#e2d4a7'}" />`).join('')).join('')}
  <g font-size="16" font-weight="bold" fill="#173c34"><text x="13" y="26">1</text><text x="13" y="120">2</text><text x="448" y="26">39</text><text x="448" y="120">40</text><text x="383" y="26" text-anchor="end">D4 · 33</text><text x="383" y="120" text-anchor="end">GND · 34</text></g>
  <path d="M392 20V55M392 79V117" stroke="#ab4629" stroke-width="3"/></svg>
  <figcaption>Top view, rotated so pin 1 is at the upper left. The highlighted pair is fourth from the right.</figcaption></figure>`;
  const buttons = root.querySelectorAll('button');
  buttons.forEach(
    (button, i) =>
      (button.onclick = () => {
        const active = button.getAttribute('aria-pressed') !== 'true';
        buttons.forEach((b) => b.setAttribute('aria-pressed', String(active && b === button)));
        root
          .querySelectorAll('[data-line]')
          .forEach((line) => (line.style.opacity = active && Number(line.dataset.line) !== i ? 0.14 : 1));
        root.querySelector('.answer').textContent = active ? leads[i][1] : 'All three connections shown.';
      }),
  );
}

export function calibrate(root) {
  root.innerHTML = `<figure><svg viewBox="0 0 440 182" role="img" aria-label="Side view of simulated travel. The pad needs to touch A/C and release without pushing into the case.">
  <rect x="17" y="161" width="407" height="10" rx="3" fill="#156252"/><rect x="40" y="69" width="89" height="92" fill="#438776"/>
  <rect x="28" y="25" width="123" height="65" rx="6" fill="#254fa2"/><text x="43" y="64" fill="white" font-size="16">SG90</text>
  <rect x="174" y="121" width="229" height="40" rx="15" fill="#242d33"/><rect id="cap" x="221" y="110" width="59" height="13" rx="6" fill="#3e716c"/>
  <text x="250" y="146" fill="white" text-anchor="middle" font-size="16">A/C</text>
  <g id="horn"><rect x="117" y="50" width="147" height="15" rx="6" fill="#fffefa" stroke="#686357"/><rect x="246" y="59" width="17" height="13" rx="4" fill="#d84b2c"/></g>
  <circle cx="122" cy="58" r="12" fill="#b6b5af"/><circle cx="122" cy="58" r="5" fill="#343d3c"/>
  <text x="305" y="38" font-size="14">Soft tip</text><path d="M303 44L268 74" stroke="#ae4329"/></svg>
  <label>Try the travel <input type="range" min="0" max="10" value="0" step="1" aria-label="Simulated horn travel"></label>
  <figcaption>Illustration only · Move the slider until the switch clicks.</figcaption></figure><div aria-live="polite" class="answer"></div>`;
  const slider = root.querySelector('input');
  slider.oninput = () => {
    const v = Number(slider.value);
    root.querySelector('#horn').setAttribute('transform', 'rotate(' + (13 + v) + ' 122 58)');
    root.querySelector('#cap').setAttribute('y', 110 + Math.min(6, Math.max(0, v - 4) * 2));
    root.querySelector('.answer').textContent =
      v === 0
        ? 'Rest. Leave a gap so you can remove the key.'
        : v < 5
          ? 'Too short. The tip has not pressed the switch.'
          : v <= 7
            ? 'Click. Stop here, then slide back to rest.'
            : 'Too far. Ease off to avoid loading the plastic case.';
  };
  slider.oninput();
}

export function rehearse(root) {
  root.innerHTML = `<div class="console"><small>Practice only · No device connected</small><p role="status"></p>
  <form><input aria-label="Practice function argument" autocomplete="off" placeholder="Type arm" maxlength="8"><button>Send</button></form>
  <div><button data-fault="timeout">Expire code</button><button data-fault="offline">Drop link</button><button data-fault="reset">Reset</button></div></div>`;
  const status = root.querySelector('p'),
    field = root.querySelector('input');
  let code = '',
    until = 0,
    busy = false,
    online = true,
    timer;
  function message(t) {
    status.textContent = t;
  }
  function reset() {
    clearTimeout(timer);
    online = true;
    busy = false;
    code = '';
    field.value = '';
    field.placeholder = 'Type arm';
    message('Send arm to ask for a code.');
  }
  function expire() {
    code = '';
    field.placeholder = 'Type arm';
    message('Code expired. No press. Send arm again.');
  }
  root.querySelector('form').onsubmit = (e) => {
    e.preventDefault();
    const arg = field.value;
    field.value = '';
    field.focus();
    if (!online) return message('Offline. Nothing queued. Reset to try again.');
    if (busy) return message('−1 · Paused after a press. Reset this practice to try again.');
    if (!code && arg === 'arm') {
      code = String(Math.floor(Math.random() * 9000) + 1000);
      until = Date.now() + 30000;
      timer = setTimeout(expire, 30000);
      field.placeholder = 'Four digits';
      return message(code + ' · Send these digits back within 30 seconds.');
    }
    if (!code) return message('−1 · Start with arm.');
    clearTimeout(timer);
    if (Date.now() >= until) return expire();
    if (arg !== code) {
      code = '';
      field.placeholder = 'Type arm';
      return message('−2 · Wrong code. Send arm for a new one.');
    }
    busy = true;
    code = '';
    message('1 · Press accepted. Cooling is still unconfirmed.');
  };
  root.querySelector('[data-fault=reset]').onclick = reset;
  root.querySelector('[data-fault=timeout]').onclick = () => {
    if (code) {
      clearTimeout(timer);
      expire();
    } else message('Ask for a code first.');
  };
  root.querySelector('[data-fault=offline]').onclick = () => {
    clearTimeout(timer);
    online = false;
    code = '';
    message(
      busy
        ? 'Link lost. An accepted press still releases locally.'
        : 'Link lost. Pending code discarded. Reset to reconnect.',
    );
  };
  reset();
}
