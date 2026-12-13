import './style.css';
import { renderGuide } from './guide.js';
import { monitorGuide, monitorDemo } from './monitor.js';
import chapters from './chapters.json';

const $ = (id) => document.getElementById(id);
const enquiry = `Hi, I have a September 2012 Toyota Prius S, DAA-ZVW30, Japanese import, right-hand drive, push-button hybrid. I want to start it while parked with the doors locked, run the climate control and cancel that remote session. No spare key left in the car.

Can you confirm the exact starter and harness for this Japanese model, with a fit sheet or demonstration? Please quote supply only and installed in NZD including GST, programming, bonnet switch and all vehicle-specific parts. Can it work without a paid app?

For a future 4G controller, does it have separate start and cancel inputs, remote-session status and actual hybrid READY feedback? Could you share the interface documentation, safety checks, driver handover, local timeout and standby current?`;

const contents = [
  `<p class="introline">Toyota bundled remote air conditioning with the solar moonroof on this generation of Japanese Prius. With a plain roof, a new button on a key won’t give you that feature.</p>
<h3>What can cool the cabin instead?</h3>
<p>A compatible starter can bring the parked hybrid into <strong>READY</strong>. That’s the green indication on the dash when the car can drive. The electric compressor can run even when the petrol engine is quiet. The engine can also start by itself.</p>
<aside><b>Always allow for exhaust</b>Test outside in the open, away from buildings and air intakes. Never run it in a garage, even with the door open. Keep the car empty. Never depend on remote climate control to keep a person or pet safe.</aside>
<p>First check the glovebox for an existing starter manual or a separate remote. If you find a model number, ask about that unit before pricing a new one. Otherwise, skip the key copy, servo and 4G board for now.</p>
<details><summary>Have the solar package and a working A/C key?</summary><p>There’s a <a href="solar.html">separate supervised button-pusher experiment</a> for those cars. It still needs a key near the car. Keep every drive key with you.</p></details>
<p class="ref"><a href="https://toyota.jp/pages/contents/prius/003_p_007/pdf/spec/prius_equipment_list_201505.pdf#page=1">Toyota Japan · equipment bundle</a> · <a href="https://manual.toyota.jp/pdf/prius/prius_201111.pdf#page=284">2012 owner’s manual · optional A/C</a></p>`,
  `<p class="introline">A listing that says “2010–2015 Prius” leaves one question open. Does this particular kit support the Japanese hybrid?</p>
<p><a href="https://www.nzautoservices.co.nz/">NZ Auto Services in Auckland</a> lists remote starts. Call <a href="tel:+6495797169">09 579 7169</a> or copy this enquiry. They haven’t confirmed fitment.</p>
<div class="quote"><p id="enquiry"></p><button id="copy">Copy enquiry</button> <span id="copied" role="status"></span></div>
<h3>Check the reply</h3>
<div class="choices" id="reply"><button>Year match only</button><button>Starter confirmed</button><button>4G inputs confirmed too</button></div>
<div class="answer" role="status" id="advice">Choose the strongest evidence the supplier gave you.</div>
<details><summary>Why skip the obvious kits?</summary>
<p><a href="https://es89.com/wp-content/uploads/toyota.pdf#page=27">Circuit Design lists ESL53 and T304K</a> for ZVW3#, but the maker specifies <a href="https://es89.com/search_result/?product=ESL53%2CESL54%2CESLT1%2CESLT2">Japan only</a>. The <a href="https://www.12volt.solutions/products/2010-2014-toyota-prius-plug-and-play-remote-start-kit-v2-1-smart-key">US plug-in kit</a> doesn’t establish support for this import.</p>
<p>For a price comparison, <a href="https://vehiclesecurity.co.nz/remote-start/">one NZ installer</a> lists a Viper system from NZ$980 before vehicle extras. Get a Prius-specific quote before using that as a budget.</p></details>
<details><summary>Add up the actual cost</summary><p>Use NZ dollars including GST and delivery. Enter zero for anything included in the kit price or already on hand.</p>
<div id="estimate"><label>Starter and harness<input type="number" min="0" step=".01" placeholder="NZ$"></label><label>Programming and fitting<input type="number" min="0" step=".01" placeholder="NZ$"></label><label>4G board and antennas<input type="number" min="0" step=".01" value="0"></label><label>Power and interface<input type="number" min="0" step=".01" value="0"></label><output>Enter both quoted costs.</output></div></details>`,
  `<p class="introline">Test the starter with its own remote first. If you can’t get cold air this way, adding cellular won’t help.</p>
<ol><li><strong>Set up outside.</strong> On a warm day set the climate to AUTO, A/C on and temperature low. Select P, apply the parking brake, switch off and close up. Keep everyone clear. Lock the empty car and keep the key outside.</li>
<li><strong>Start from beside the car.</strong> Follow the supplier’s procedure. Check for READY from outside, verify the doors stay secure and confirm the climate resumes. A silent engine is normal. Compare shaded cabin temperatures before and after the trial.</li>
<li><strong>Cancel the session.</strong> Check that READY goes out. In a second supervised trial, let the starter’s built-in timer expire. Confirm shutdown with the phone offline.</li>
<li><strong>Check protection with the installer.</strong> Have them demonstrate the Park, bonnet and brake interlocks, key requirement and what happens on entry. Don’t try to move the car to test these.</li></ol>
<aside><b>What “stop” means here</b>Cancel only a parked session started by this remote system. After driver takeover the phone must lose control. Never send a shutdown to a car being driven.</aside>
<p>If any check fails, keep the cellular controller disconnected and resolve it with the supplier. <a href="#stage">Practice the sequence above ↑</a></p>`,
  `<p class="introline">The DIY part is the link between your phone and a supported starter. The starter must handle the car’s safety checks locally, even with no signal.</p>
<ol><li><strong>Phone → Soyspray.</strong> Open private Home Assistant over Tailscale. Keep controls off the public guide and out of voice routines.</li>
<li><strong>Soyspray → Particle.</strong> Your server would send an authenticated HTTPS request. The Muon connects out to Particle over 4G. The phone and car both need service.</li>
<li><strong>Muon → starter.</strong> Use only the supplier’s documented, isolated interface. Require separate start and cancel commands with fresh session and READY feedback. Leave all vehicle wiring and safety functions to the compatible kit.</li></ol>
<h3>Why one toggle is a deal breaker</h3>
<p>Imagine you request a start and the reply gets lost. A second press could stop a running session. A late “stop” could start a new one. The <a href="https://www.directeddealers.com/manuals/IG/Viper/N5X05%202016-01%20web.pdf#page=9">Viper 5X05 manual</a> illustrates a toggle input and an output that activates during an attempt. That signal alone can’t prove READY.</p>
<p>Require short-lived, single-use commands. Reject duplicates and stale requests after reconnection. If feedback disappears, show <strong>unknown</strong>, never retry automatically and let the local timer protect the car.</p>
<aside><b>Where the build stops today</b>No starter interface has been verified for this car. The simulator runs in your browser. The download below only reads sensors and requests GPS. It cannot start or stop a car.</aside>`,
  monitorGuide,
];

renderGuide({
  chapters,
  key: 'explain.prius.parked.done',
  short: ['Equipment', 'Fit & price', 'Car test', '4G link', 'Monitor'],
  contents,
});
monitorDemo();
$('enquiry').textContent = enquiry;
$('copy').onclick = async () => {
  try {
    await navigator.clipboard.writeText(enquiry);
    $('copied').textContent = 'Copied. Nothing sent.';
  } catch {
    const range = document.createRange();
    range.selectNodeContents($('enquiry'));
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    $('copied').textContent = 'Text selected. Use Copy.';
  }
};
const advice = [
  'Hold off. Ask for the Japanese ZVW30 fit sheet and exact harness. Keep the money for the starter.',
  'Check the installed cost and safety demonstration. Its own remote might be enough nearby. Wait for the interface documentation before buying 4G parts.',
  'Check that cancel can never start a new session and that READY is independently verified. Prove the stand-alone starter first.',
];
[...$('reply').children].forEach(
  (button, i) =>
    (button.onclick = () => {
      for (const choice of $('reply').children)
        choice.setAttribute('aria-pressed', String(button === choice));
      $('advice').textContent = advice[i];
    }),
);
$('estimate').oninput = () => {
  const fields = [...$('estimate').querySelectorAll('input')];
  $('estimate').querySelector('output').textContent = fields.every((f) => f.value !== '' && f.validity.valid)
    ? 'Estimated total · NZ$' + fields.reduce((sum, f) => sum + Number(f.value), 0).toFixed(2)
    : 'Enter nonnegative amounts in every row.';
};

const states = {
  parked: [
    'Parked · OFF',
    'The car is empty, locked and outside. Try a start or simulate an open bonnet.',
    ['Request start', 'pending'],
    ['Bonnet open', 'blocked'],
  ],
  blocked: [
    'Start blocked',
    'The starter refuses a start with the bonnet open. Closing it must never trigger a start.',
    ['Close bonnet', 'parked'],
  ],
  pending: [
    'Request received',
    'The board got the message. Wait for the car to confirm READY.',
    ['Receive READY', 'ready'],
    ['Lose signal', 'unknown'],
  ],
  ready: [
    'READY · Parked session',
    'The local timer is running. Stop can only cancel this session.',
    ['Request stop', 'ending'],
    ['Driver takes over', 'driver'],
  ],
  ending: [
    'Stop requested',
    'Wait for confirmation that READY has gone out.',
    ['Receive OFF', 'parked'],
    ['Lose signal', 'unknown'],
  ],
  driver: [
    'Driver in control',
    'The remote session has ended. The phone can no longer stop the car.',
    ['Reset demo', 'parked'],
  ],
  unknown: [
    'State unknown',
    'No automatic retry. The starter still has its own timer. Verify the car locally.',
    ['Verify OFF locally', 'parked'],
  ],
};
function show(id) {
  const [state, hint, primary, other] = states[id];
  $('state').textContent = state;
  $('hint').textContent = hint;
  $('lamp').setAttribute('fill', id === 'ready' ? '#7dffae' : id === 'parked' ? '#b3c4bc' : '#ffc876');
  for (const [button, action] of [
    [$('nextState'), primary],
    [$('fault'), other],
  ]) {
    button.hidden = !action;
    button.textContent = action?.[0] || '';
    button.onclick = action ? () => show(action[1]) : null;
  }
}
show('parked');
