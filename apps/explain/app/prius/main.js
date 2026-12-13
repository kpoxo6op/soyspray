import './style.css';
import { monitorGuide, monitorDemo } from './monitor.js';
import chapters from './chapters.json';
import { dock } from './model.js';
import { wiring, calibrate, rehearse } from './practice.js';

const $ = (id) => document.getElementById(id);
const key = 'explain.prius.done';
const manual = 'https://manual.toyota.jp/pdf/prius/prius_201111.pdf#page=284';
const datasheet = 'https://docs.particle.io/reference/datasheets/m-series/muon-datasheet/';
const short = ['Key test', 'Parts & files', 'Print', 'Controller', 'Wiring', 'Alignment', 'Phone test', 'Dashboard'];
const digits = (i) => String(i + 1).padStart(2, '0');
const contents = [
  `<p class="introline">A/C means air conditioning. The car must already have Toyota’s remote cooling option. Copying a key can’t add that equipment.</p>
<aside><b>The limit of this project</b>4G reaches the controller wherever it has service. The key still needs to be near the car. This is a supervised prototype. A normal spare can unlock and start the car. Keep it with you when the test ends.</aside>
<ol>
<li>On a warm day, park outside, select P and set the cabin temperature low. Turn the wipers off, shut the windows and switch the car off.</li>
<li>Get everyone out. Close the bonnet, doors and hatch. Make sure nobody is working on the car. Lock it and stand nearby.</li>
<li>Hold the small <strong>A/C</strong> button for about two seconds. Listen for the fan and feel for cold air when you open the door. Opening a door stops cooling. Two quick A/C taps also stop it.</li>
</ol>
<figure class="testkey"><svg viewBox="0 0 370 132" aria-label="A key with a round A/C button below and to the right of the lock buttons" role="img">
<g transform="translate(16 8)"><rect x="4" y="3" width="80" height="111" rx="21" fill="#acaba3"/><rect x="5" y="3" width="78" height="108" rx="20" fill="#272e34"/><g fill="#414b51" stroke="#111"><rect x="24" y="15" width="40" height="22" rx="8"/><rect x="24" y="38" width="40" height="22" rx="8"/></g><circle cx="60" cy="79" r="14" fill="#1a2326" stroke="#82e3da" stroke-width="2"/><g fill="white" font-size="10" text-anchor="middle"><text x="44" y="30">LOCK</text><text x="44" y="52">OPEN</text><text x="60" y="83">A/C</text></g></g>
<path d="M92 87H121L144 64H159" stroke="#bc452c" fill="none" stroke-width="2"/><text x="169" y="57" font-size="18" font-weight="bold">Hold A/C</text><text x="169" y="81" font-size="14">One long press</text><text x="169" y="102" font-size="14">Up to 3 min of cooling</text></svg></figure>
<p><strong>What happened?</strong></p><div class="choices" id="outcome"><button>Cold air</button><button>Nothing happened</button><button>No A/C button</button></div><div class="answer" id="diagnosis" aria-live="polite">Try this by hand before ordering the electronics.</div>
<details><summary>Can this stay in the car?</summary><p>Only consider unattended use if a qualified supplier can provide a secured, vehicle-compatible control that operates cooling without granting entry or drive access. Ask for a demonstration on the exact car. No such part has been verified for this build. An ordinary copied fob in a box fails this requirement.</p><p>You would also need a protected parked power supply, measured standby current and an enclosure rated for cabin temperatures. Until then, use a helper with the key to test 4G from a distance. Never rely on remote cooling for people or animals.</p></details>
<p class="ref"><a href="${manual}">Toyota manual · pp. 282–285</a> · Japanese-market 2012 Prius</p>`,
  `<p class="introline">Borrow the controller if you can. It’s the expensive part, and a successful 4G test won’t make an ordinary spare safe to leave behind.</p>
<div class="materials">
<div><b><a href="https://store.particle.io/products/muon-lte-cat1-3g-2g-wi-fi-lorawan-dev-board-for-europe">Particle Muon 524 ↗</a></b><p>Choose the M524 version, sold as “Europe”. It includes a cellular modem, embedded SIM and antenna. Particle lists NZ 4G coverage. Don’t buy the North American M404.</p></div>
<div><b><a href="https://www.nznelectronics.co.nz/products/sg90-micro-servo-9g">SG90 servo · 180° ↗</a></b><p>About NZ$4.39 before delivery. A small motor that turns to a chosen angle. Get the positional version with a single arm and centre screw. The 360° version keeps spinning.</p></div>
<div><b>Two power connections</b><p>One USB-C PD source with a 9 V profile and a C-to-C cable for the Muon. One regulated 5 V supply rated at least 1 A for the servo, with a labelled screw-terminal breakout. Use a data cable for setup.</p></div>
<div><b>Bench supplies</b><p>Female jumpers for the header, male leads for the servo plug, a three-way ground connector, multimeter, two narrow cable ties, foam tape, soft rubber, small screwdriver and filament. Use insulated joins. No soldering on the key.</p></div>
</div>
<aside><b>What “free” covers</b>The board costs money. Particle’s personal plan includes 100 MB and 100,000 cloud operations monthly across your account. This build sends a request only when you ask. It needs no separate SIM, Tailscale client or polling loop. <a href="https://docs.particle.io/notes/plans/">Plan limits</a> · <a href="https://docs.particle.io/reference/datasheets/m-series/msom-datasheet/">NZ carriers</a></aside>
<details><summary>Is the prototype worth buying?</summary><p>Before ordering, ask the locksmith whether they can demonstrate a cooling control that cannot open or drive the car. If you only want unattended cooling and they can supply only a normal key, stop before buying the Muon.</p>
<p>Enter prices in NZ dollars after currency conversion and delivery. The SIM costs nothing extra within the free allowance.</p>
<div id="estimate"><label>Muon, delivered <input type="number" min="0" placeholder="NZ$" step=".01"></label><label>Servo <input type="number" min="0" value="4.39" step=".01"></label><label>Key or remote <input type="number" min="0" placeholder="NZ$" step=".01"></label><label>Power, wires and print <input type="number" min="0" placeholder="NZ$" step=".01"></label><output>Fill every row. Enter 0 for parts you own.</output></div></details>
<h3>Files for the bench</h3>
<div class="downloads"><a download href="dock.stl">Dock + guides <small>STL ↓</small></a><a download href="dock.scad">Adjust dimensions <small>SCAD ↓</small></a><a download href="cool.cpp">Servo firmware <small>C++ ↓</small></a><a href="#monitor">Optional telemetry + dashboard <small>Step 08 ↓</small></a></div>
<p class="ref">Prototype files. Check the fit and movement on the bench. The page has no connection to your car.</p>`,
  `<p class="introline">The raised block carries the motor. Three loose stops locate the key so you can lift it out without undoing anything.</p>
<div id="layout"></div>
<ol><li>Open <a download href="dock.stl">dock.stl</a> in your slicer in millimetres. You should see a flat <b>82 × 105 mm</b> base and three separate stops. Keep all four pieces flat as supplied.</li>
<li>For an indoor trial, start with PLA, 0.2 mm layers, three walls and 15% infill. The short tunnels bridge across 4 mm. Check the preview for clear passages. Leave supports off.</li>
<li>Pass two 2.5 mm cable ties through the raised block from side to side. Lay the servo on its side so the shaft faces the open end of the plate and sits to the right. Keep the arm off for now.</li>
<li>Check the servo can sit square without pinching the leads. Tighten the ties gently behind the tabs. Use the paired slots on the left for lead strain relief. The controller sits separately on an insulated surface. Leave the loose stops untaped.</li></ol>
<details><summary>My servo or key doesn’t fit</summary><p>The design assumes a 23 × 12 × 23 mm servo body. The flat top of the block supports part of it so the key can slide alongside. Raise or lower <code>height</code> in <a download href="dock.scad">dock.scad</a> in OpenSCAD. Press F6, then export STL. The loose stops can also be printed separately with <code>part="guides"</code>. A trial fit on your key is essential.</p></details>`,
  `<p class="introline">Get the board online by itself first. If you can see it from the phone now, any later problem is easier to isolate.</p>
<ol><li>With power off, follow <a href="https://docs.particle.io/getting-started/device-setup/muon/">Particle’s Muon setup pictures</a> to connect the supplied antennas to their matching sockets. Leave the motor disconnected.</li>
<li>Use USB-C to USB-C with a suitable powered port. If the board stays dark, check the port can supply USB PD at 9 V. A USB-A adapter won’t power this board.</li>
<li>On a computer, open <a href="https://setup.particle.io/">Particle setup</a> in Chrome. Add the Muon to your personal account, activate its SIM and update Device OS. Check it appears online in <a href="https://console.particle.io/">Console</a>.</li>
<li>Install the <a href="https://docs.particle.io/cli/">Particle CLI</a>. Save <a href="cool.cpp" download>cool.cpp</a> by itself in an empty folder. In a terminal in that folder, sign in and identify your own device name.</li></ol>
<pre>particle login
particle list</pre>
<p>The device you just set up should be online. Compile for the M-SoM inside the Muon, then replace <code>YOUR_DEVICE</code> with that board’s name. These commands send the source to Particle’s build service and flash that one board.</p>
<pre>particle compile msom cool.cpp --saveTo cool.bin
particle flash YOUR_DEVICE cool.bin</pre>
<p>Wait for it to reconnect. Open the device in Console and look under <strong>Functions</strong> for <code>cool</code>. Leave it alone until the servo is connected. If it’s missing, check the device name, firmware build result and online status.</p>`,
  `<p class="introline">The orange lead carries instructions. The red lead supplies power. The brown lead provides a common reference so both devices agree on the signal.</p>
<div id="wires"></div>
<ol><li>Unplug both supplies. Locate pin 1 on the Muon’s long connector using the <a href="${datasheet}#pinout-diagram">official drawing</a>. Count pairs from that end. Pins 33 and 34 are the fourth pair in from the other end.</li>
<li>Connect ground first. Join servo brown, the 5 V supply’s negative terminal and Muon pin 34 together. Connect orange to pin 33. Keep red disconnected.</li>
<li>Power only the separate supply and measure across its labelled terminals. With the black probe on minus and red on plus, expect about <b>+5 V</b>. Unplug it again. Connect the servo’s red lead to plus.</li>
<li>Keep the key and arm off. Insulate exposed joins. Power the servo supply and then the Muon. A short centring movement is normal. Disconnect both supplies before changing wiring.</li></ol>
<aside><b>Keep 5 V away from the signal pin.</b>The Muon’s inputs tolerate only 3.3 V. Don’t power the servo from a signal pin, connect vehicle voltage to the board or tap the car’s wiring. <a href="${datasheet}">Power and pin limits</a></aside>`,
  `<p class="introline">The horn is the little plastic arm that fits over the shaft. The goal is a light tap with a clear gap at rest.</p>
<div id="alignment"></div>
<ol><li>After the board has centred the bare shaft, disconnect power. Without turning the shaft, place the short horn pointing right and slightly down. Fit its screw and add a small soft pad to the tip.</li>
<li>Leave the key out. Follow the <a href="#test">phone test</a> once. Watch the direction. If the arm lifts, change <code>DOWN</code> from 96 to 84 in the source, rebuild and flash with the key out.</li>
<li>After it returns to rest, disconnect power. Slide the key under the pad. Rotate the key until the pad sits above A/C only. Use a paper strip to check there is a small gap. Tape the side guides and end stop to the base, leaving the key removable.</li>
<li>Remove the key. Power up, wait for centring and repeat with a folded paper dummy the same height as the key. Adjust the pad or change the angle one degree at a time. If the motor buzzes or the key rocks, stop and reduce the travel.</li></ol>
<p>The program holds for 1.8 seconds, returns, then ignores more requests for three minutes. A reset clears this pause and can move the horn. Keep the key out during startup, flashing and power changes.</p>`,
  `<p class="introline">First rehearse here. Then try the same two calls in Particle Console with the key removed.</p>
<div id="practice"></div>
<h3>Prove the 4G link</h3>
<ol><li>Use a location with cellular coverage. Keep the Muon off known Wi-Fi networks. Turn Wi-Fi off on the phone. In <a href="https://console.particle.io/">Particle Console</a> select the online Muon and find <code>cool</code>.</li>
<li>Send <code>arm</code> as its argument. Read the four-digit number it returns. Send that number back to the same function within 30 seconds. A reply of <code>1</code> means the board accepted a press.</li>
<li>Watch the real arm move down once and release. On a timeout, check its position and wait out the pause. Don’t repeat blindly. The code is a confirmation step. Your Particle account controls access.</li></ol>
<h3>Prove the car responds</h3>
<p>Repeat the <a href="#range">parking checks</a>. Have a helper stand outside beside the car, holding the powered dock and spare key. Only insert the key after the arm is resting. From another location send a fresh pair of calls. The helper should see one press, hear the fan and verify cool air. Have them remove and take the key immediately afterwards.</p>
<aside><b>Three separate results</b>Console confirms the request. A person can confirm the press. Only checking the car confirms cooling. Even if all three pass, the prototype still needs someone with the key beside the car. It is not an unattended installation.</aside>
<details><summary>The arm moved, but the cabin stayed hot</summary><p>Try the key manually again. If it works, inspect the pad’s contact and make sure it completely releases. If it doesn’t, check the doors, bonnet, settings, battery charge and outside temperature. Cooling can finish early. A door opening ends it.</p></details>
<details><summary>What do negative replies mean?</summary><p><b>−1</b> means busy or not armed. Wait for the pause to finish and start from “arm”. <b>−2</b> cancels a wrong or stale confirmation. <b>−3</b> means the servo output could not attach. Check the firmware target and D4. The board has no physical position sensor.</p></details>
<details><summary>What can I use on my own today?</summary><p>Carry the key and hold A/C as you approach. If the car also has Toyota’s solar ventilation switch, enable it with the car switched on before parking. In enough sunlight the fan starts after about ten minutes. It replaces hot air with outside air. The A/C button then runs the compressor. <a href="https://manual.toyota.jp/pdf/prius/prius_201111.pdf#page=281">Toyota manual · pp. 279–280</a></p></details>`,
  monitorGuide,
];

$('chapters').innerHTML = chapters
  .map(
    ({ id, title, section }, i) =>
      `<section id="${id}"><div class="kicker">${digits(i)} &nbsp; / &nbsp; ${section}</div><h2>${title}</h2>${contents[i]}
<div class="end"><button class="tick" aria-pressed="false">Mark complete</button>${chapters[i + 1] ? `<a href="#${chapters[i + 1].id}">${short[i + 1]} →</a>` : '<a href="#top">Back to top ↑</a>'}</div></section>`,
  )
  .join('');
$('map').innerHTML = chapters
  .map(({ id }, i) => `<a href="#${id}"><span>${digits(i)}</span> ${short[i]}</a>`)
  .join('');
const links = [...$('map').children];
const ticks = [...document.querySelectorAll('.tick')];
let done = new Set();
function load() {
  try {
    done = new Set(JSON.parse(localStorage.getItem(key) || '[]'));
  } catch {}
  update();
}
function update() {
  let n = 0;
  ticks.forEach((button, i) => {
    const checked = done.has(chapters[i].id);
    n += Number(checked);
    button.setAttribute('aria-pressed', String(checked));
    button.textContent = checked ? '✓ Complete' : 'Mark complete';
    links[i].firstElementChild.textContent = checked ? '✓' : digits(i);
  });
  $('progress').textContent = n + ' of ' + chapters.length + ' complete';
}
ticks.forEach(
  (button, i) =>
    (button.onclick = () => {
      const id = chapters[i].id;
      if (done.has(id)) done.delete(id);
      else done.add(id);
      try {
        localStorage.setItem(key, JSON.stringify([...done]));
      } catch {}
      update();
    }),
);
load();
window.addEventListener('storage', load);
function section() {
  let active = -1;
  chapters.forEach(({ id }, i) => {
    if ($(id).getBoundingClientRect().top < innerHeight * 0.4) active = i;
  });
  links.forEach((link, i) => link.classList.toggle('active', i === active));
}
window.addEventListener('scroll', section, { passive: true });
section();
const replies = [
  'The car has the feature. Repeat with the spare before building the dock. Keep that spare under your control.',
  'Wait for a warm day. Check the temperature setting, door and bonnet latches and key battery. Low hybrid charge can also block cooling. If a second manual trial fails, stop here and confirm the option with Toyota.',
  'Stop here. A replacement shell or an added button cannot install remote A/C. Verify the equipment before paying for a copy.',
];
[...$('outcome').children].forEach(
  (b, i) =>
    (b.onclick = () => {
      for (const el of $('outcome').children) el.setAttribute('aria-pressed', String(el === b));
      $('diagnosis').textContent = replies[i];
    }),
);
$('estimate').oninput = () => {
  const fields = [...$('estimate').querySelectorAll('input')];
  $('estimate').querySelector('output').textContent = fields.every((f) => f.value !== '' && f.validity.valid)
    ? 'Estimated total · NZ$' + fields.reduce((sum, f) => sum + Number(f.value), 0).toFixed(2)
    : 'Fill every row with a nonnegative amount. Enter 0 for parts you own.';
};
monitorDemo();
wiring($('wires'));
calibrate($('alignment'));
rehearse($('practice'));
$('layout').innerHTML =
  `<svg viewBox="0 0 480 212" role="img" aria-label="Exploded top view. Raised block at top left, two long stops on the sides and one short stop across the bottom."><rect x="148" y="10" rx="10" width="152" height="192" fill="#b6d8c9"/><path d="M185 18h32v28h-32z" fill="#176553"/><path d="M185 25h32m-32 13h32" stroke="white" stroke-width="4"/><rect x="223" y="38" width="62" height="112" rx="18" stroke="#276356" fill="none" stroke-dasharray="4 3"/><path d="M217 94v25m74-25v25M238 155h32" fill="none" stroke="#166151" stroke-width="6"/><g stroke="#a93620" fill="none"><path d="M111 29H179M99 118H154"/><path d="M299 106H351M259 161L309 178H351"/></g><g font-size="14" fill="#162929"><text x="12" y="24">Raised block</text><text x="12" y="46">Tie tunnels</text><text x="12" y="112">Base plate</text><text x="358" y="102">Side stops × 2</text><text x="358" y="174">End stop</text><text x="254" y="75" text-anchor="middle">Key</text></g></svg>`;
try {
  dock($('model'));
} catch {
  $('stage').innerHTML =
    '<p>3D view unavailable. <a href="#print">View the printable layout</a> or <a href="#fit">try the arm adjustment</a>.</p>';
}
if (chapters.some((c) => '#' + c.id === location.hash))
  requestAnimationFrame(() => $(location.hash.slice(1)).scrollIntoView());
