export const STL = [
    ['bench_gauge', 'Bore gauge'],
    ['mock_open_shell', 'Shell'],
    ['bench_hatch', 'Hatch'],
    ['pearl_v3_1_pole_cap', 'Cap'],
    ['mock_floor', 'Floor'],
    ['mock_bridge', 'Bridge'],
    ['mock_board_dummy_print_twice', 'Board blank × 2'],
    ['mock_cell_dummy', 'Cell blank'],
].map(([file, name]) => ({ file: file + '.stl', name }));

const masses = ['Shell', 'Hatch', 'Cap', 'Left duct', 'Right duct', 'Lift duct', 'All other parts', 'Net lift'];
const number = (id, label) =>
    `<label>${label}<input type="number" step="any" min="0" inputmode="decimal" id="${id}"></label>`;
export function bench(root) {
    root.innerHTML = `<p id="storage">Saved in this browser</p>
  <details data-for="meter wire solder divider"><summary>Resistance · kΩ</summary>
  <p>Touch bare metal with both tips. Use isolated parts only. A and C are the outside legs. B is the tap.</p>
  <div class="fields">${number('r1', 'Loose A–B')}${number('r2', 'Loose B–C')}${number('ab', 'A–B')}${number('bc', 'B–C')}${number('ac', 'A–C')}</div>
  <output id="ohms"></output></details>
  <details data-for="print motors spin lock"><summary>Pod parts and motor fit</summary>
  <p>Allow about 5 g of PETG for the gauge and one side duct. Use the same material for both.</p>
  <p>The full fit set uses about 45 g including supports in a sample slice with 6.2 mm ducts. Set aside 60 g for retries.</p>
  <p>Choose the smallest hole that accepts the can by hand. Check all three motors. Retention is a separate check.</p>
  <select aria-label="Free fit" id="bore"><option value="">Select a bore</option><option value="64">6.4 mm</option><option value="62">6.2 mm</option><option value="60">6.0 mm</option><option value="stop">All bind</option></select>
  <div id="duct"></div>
  <p>For fitting only. Use the blanks in the loose tray. Keep the cell out.</p>
  <div class="fields">${STL.map((f) => `<a download href="files/${f.file}">${f.name} ↓</a>`).join('')}</div></details>
  <details data-for="routes control power verify"><summary>Wiring plan · unpowered</summary>
  <p>Proposed XIAO ESP32-S3 Sense layout. The three generic USB-C ESP32 boards have no confirmed match. Verify each pad against the exact board and schematic before soldering.</p>
  <h3>Motor channels</h3>
  <p>Read each row from controller pins to driver inputs 1 and 2. The matching output pair goes only to that motor.</p>
  <table><thead><tr><th>Motor</th><th>Inputs</th><th>Outputs</th></tr></thead><tbody>
  <tr><td>Left</td><td>D3, D2 → L A</td><td>L A1, A2</td></tr>
  <tr><td>Right</td><td>D5, D4 → R A</td><td>R A1, A2</td></tr>
  <tr><td>Lift</td><td>D0, D1 → L B</td><td>L B1, B2</td></tr></tbody></table>
  <p>Trace the AliExpress modules separately. Identify VM, ground, sleep, fault, current sense and unused inputs. Never infer a pass-through supply from another carrier.</p>
  <h3>Camera and range</h3>
  <p>Seat the camera assembly squarely on its matching connector with power removed. Check antenna clearance before closure. Keep D8–D10 free of microSD use.</p>
  <p>For a confirmed Pololu 3415 carrier, plan 3V3 to VIN, common ground to GND, D8 to SCL and D9 to SDA. Verify bus configuration and idle levels before testing.</p>
  <h3>Power and sensing</h3>
  <p>Plan protected 1S positive through a rated disconnect to separate controller and driver branches. Return each ground to the common supply return. Verify regulator requirements first.</p>
  <p>The proposed sense path runs from switched positive through 10 kΩ to B, then 10 kΩ to ground. At 4.20 V the unloaded midpoint is 2.10 V. Verify D10 input limits and loading before connecting B.</p>
  <p>Measure every branch with sources removed. Check intended continuity end to end and compare adjacent pads against their baseline. Stop on a new short, intermittent contact or unexplained reading.</p>
  <p>Keep USB and battery disconnected until polarity, isolation, charging, load limits, cutoff and retention are verified. Never charge through an unverified board.</p>
  <p><a href="https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/">Controller reference</a> · <a href="https://www.ti.com/product/DRV8833">Driver IC</a> · <a href="https://www.pololu.com/product/3415">Range carrier</a></p></details>
  <details data-for="float finish"><summary>Mass and lift · g</summary>
  <p>Weigh the six bare parts separately. Include all remaining hardware, wiring, floor, bridge, mounts and attachment in the seventh reading. Exclude blanks, gauge and trim.</p>
  <div class="fields">${masses.map((m, i) => number('g' + i, m)).join('')}</div><output id="mass"></output>
  <p>Net lift is the load the filled orb just supports. Count the thread and cup. Repeat after temperature changes. No mass result verifies flight safety.</p></details>
  <label>Bench notes<textarea id="notes" rows="4" placeholder="Pad names, lead lengths, fit, date, room temperature"></textarea></label>`;
    const get = (id) => root.querySelector('#' + id);
    const fields = [...root.querySelectorAll('input,select,textarea')];
    const key = 'pearl.bench.1';
    const num = (id) => get(id).valueAsNumber;
    function update() {
        const [a, b, c] = ['ab', 'bc', 'ac'].map(num);
        const valid = [a, b, c].every(Number.isFinite);
        get('ohms').textContent = !valid
            ? 'Enter all three joined readings.'
            : [a, b].some((x, i) => x < 9.5 || x > 10.5 || Math.abs(num('r' + (i + 1)) - x) > 0.3) ||
                Math.abs(a + b - c) > 0.3
              ? 'Recheck units, contacts and joints. Screening limits are 9.5–10.5 per half and 0.30 kΩ difference.'
              : 'Sum ' + (a + b).toFixed(2) + ' kΩ. End-to-end difference ' + Math.abs(a + b - c).toFixed(2) + ' kΩ.';
        const bore = get('bore').value;
        get('duct').replaceChildren();
        if (bore === 'stop') get('duct').textContent = 'Stop. Check can diameter and burrs.';
        else if (['60', '62', '64'].includes(bore))
            for (const kind of ['side', 'lift']) {
                const a = document.createElement('a');
                a.href =
                    'files/' + (bore === '60' ? 'pearl_v3_1_' + kind + '_duct' : 'bench_' + kind + '_' + bore) + '.stl';
                a.download = '';
                a.textContent = kind === 'side' ? 'Side duct × 2 ↓' : 'Lift duct ↓';
                get('duct').append(a);
            }
        const g = masses.map((_, i) => num('g' + i));
        const pod = g.slice(0, 7).reduce((a, b) => a + b);
        const diff = g[7] - pod;
        get('mass').textContent = g.some((x) => x <= 0)
            ? 'Check zero or negative entries.'
            : !Number.isFinite(pod)
              ? 'Enter seven masses.'
              : 'Pod ' +
                pod.toFixed(2) +
                ' g. ' +
                (!Number.isFinite(diff)
                    ? 'Enter measured lift.'
                    : Math.abs(diff) < 0.005
                      ? 'Balanced to 0.01 g.'
                      : Math.abs(diff).toFixed(2) + (diff > 0 ? ' g upward surplus.' : ' g lift shortfall.'));
    }
    const warn = () => (get('storage').textContent = 'Storage unavailable. Keep a paper copy.');
    let saved = {};
    try {
        saved = JSON.parse(localStorage.getItem(key) || '{}') || {};
        for (const f of fields) if (f.id in saved) f.value = saved[f.id];
    } catch {
        warn();
    }
    root.addEventListener('input', (e) => {
        update();
        try {
            saved[e.target.id] = e.target.value;
            localStorage.setItem(key, JSON.stringify(saved));
        } catch {
            warn();
        }
    });
    update();
}
