export const monitorGuide = `
<p class="introline">This optional bench project works without a starter or spare key. The Muon already has a modem, GPS receiver and thermometer. Add one sensor at a time. A microcontroller sitting in the sun can run much hotter than the air around it.</p>
<div class="downloads"><a href="monitor.tar.gz" download>Sensors + GPS + Home Assistant <small>tar.gz ↓</small></a></div>
<p>Try the dashboard below before buying parts. These are sample readings. The actual card uses your own Home Assistant, never this web page.</p>
<div id="preview">
  <small>Dashboard practice · sample data</small>
  <div class="values"><div>Board<b>33.5 °C</b></div><div>Cabin air<b id="air">—</b></div><div>Auxiliary<b id="aux">—</b></div></div>
  <div class="choices"><button id="withAir" aria-pressed="false">Add air sensor</button><button id="withMeter" aria-pressed="false">Add voltmeter</button><button id="withGPS" aria-pressed="false">Try GPS</button></div>
  <p id="position" role="status">GPS idle · No coordinates requested.</p>
</div>
<h3>1. Read what’s already there</h3>
<p>Use a <a href="https://store.particle.io/products/muon-lte-cat1-3g-2g-wi-fi-lorawan-dev-board-for-europe">Muon 524</a> (sold as Europe). Check <a href="https://docs.particle.io/reference/datasheets/m-series/msom-datasheet/">New Zealand coverage</a> before ordering. The embedded SIM connects to Particle. You pay for the hardware. Cellular service can cost $0 per month while you qualify for the free plan and stay within its shared limits.</p>
<ol><li>With power off, follow <a href="https://docs.particle.io/getting-started/device-setup/muon/">the setup pictures</a> to attach antennas including GPS. Use USB-C Power Delivery with a 9 V profile on the bench.</li>
<li>Visit <a href="https://setup.particle.io/">Particle setup</a> to claim the board, activate the SIM and update Device OS. Verify it’s online in <a href="https://console.particle.io/">Console</a> with Wi-Fi unavailable.</li>
<li>Install the <a href="https://docs.particle.io/cli/">Particle CLI</a>, unpack the download and open a terminal in the folder with <code>project.properties</code>. Substitute your device name below. This replaces any previous firmware.</li></ol>
<pre>particle login
particle list
particle compile msom . --saveTo monitor.bin
particle flash YOUR_DEVICE monitor.bin</pre>
<p>Wait ten seconds, then read <code>sensors</code> in Particle Console. Expect a number for <code>board</code>. The other two fields should be <code>null</code> until their sensors are installed. If all three are missing, check that setup enabled peripheral power.</p>
<p>For a location, go outside with the antenna facing the sky. Send <code>fix</code> to <code>locate</code>, wait up to 90 seconds and read <code>position</code>. A fix lasts about five minutes on the device. It locates the board, so it only locates the car if they’re together.</p>
<h3>2. Add only what you need</h3>
<p>Power off before wiring. Use the Qwiic socket, a four-wire connection that shares power and two data lines between sensors. Use 3.3 V breakouts. Match the labels at both ends.</p>
<figure class="bus"><svg viewBox="0 0 460 184" role="img" aria-label="Four labelled lines from Muon Qwiic to a 3.3 volt splitter. Both sensors connect to the same four lines.">
<rect x="2" y="25" width="109" height="130" rx="9" fill="#1a443e"/><rect x="211" y="25" width="84" height="130" rx="9" fill="#1a443e"/>
<path d="M111 49H211M111 76H211M111 103H211M111 130H211" stroke="#537871" stroke-width="4"/>
<path d="M295 58H326V42H352M295 121H326V142H352" stroke="#537871" stroke-width="6" fill="none"/>
<rect x="352" y="9" width="106" height="65" rx="7" fill="#e5d6bc"/><rect x="352" y="109" width="106" height="65" rx="7" fill="#e5d6bc"/>
<g font-size="16" text-anchor="middle" fill="#fff"><text x="56" y="81">Muon</text><text x="56" y="104">Qwiic</text><text x="253" y="96">Splitter</text></g>
<g text-anchor="middle" font-size="15" fill="#163b32"><text x="161" y="43">3.3 V</text><text x="161" y="70">GND</text><text x="161" y="97">SDA</text><text x="161" y="124">SCL</text><text x="405" y="36">TMP112</text><text x="405" y="57">0x49</text><text x="405" y="135">INA226</text><text x="405" y="156">0x40</text></g></svg><figcaption>Each branch carries the same four wires. One sensor can plug in directly. The board thermometer already occupies address 0x48.</figcaption></figure>
<ol>
<li><strong>Cabin air.</strong> Choose a TMP112 breakout with a selectable address. Follow its board markings to set 0x49. Position it away from sunlight, the board and vent outlets. Compare against a room thermometer first.</li>
<li><strong>Auxiliary voltage.</strong> Choose an INA226 breakout with a separate VBUS input. Use 0x40. For a bench check only, measure a known low-voltage DC source with its positive on VBUS and its negative on common ground. Compare with a multimeter. This measures volts only. Leave the shunt out of the circuit.</li>
</ol>
<aside><b>Stop before vehicle wiring</b>Use only a fused, transient-protected and calibrated sensing connection for the car’s 12 V auxiliary battery. A bare breakout is a bench part. Never connect vehicle voltage to the Muon header or Qwiic socket. Stay clear of the hybrid battery and orange cables.</aside>
<h3>3. Connect a private dashboard</h3>
<p>Open Home Assistant through Tailscale. Home Assistant talks to Particle over HTTPS. The board connects out to Particle over its cellular link. This uses Particle as an intermediary and needs no public Home Assistant port.</p>
<ol>
<li>Read <code>README.md</code> in the download. Copy the three device URLs and authorization entry from <code>secrets.example.yaml</code> into the private server’s secrets store, replacing the placeholders there. Keep the token out of dashboards and Git.</li>
<li>Install <code>prius.yaml</code> as a <a href="https://www.home-assistant.io/docs/configuration/packages/">Home Assistant package</a>. Check configuration, restart and verify the three sensors. Paste <code>card.yaml</code> into a Manual card on a private dashboard.</li>
<li>Tap <strong>Request a GPS fix</strong>. After acquisition, run <code>rest_command.prius_position</code> in Developer Tools → Actions to read the coordinates privately. They pass through Particle. This card does not save a route.</li>
</ol>
<h3>4. Budget data and parked power</h3>
<div id="budget">
<label>Minutes between reads<input type="range" min="1" max="30" value="5" id="interval"></label>
<label>Measured bytes per read<input type="number" min="1" step="1" value="1000" id="bytes"></label>
<label>Parked current at 12 V, mA<input type="number" min="0" step="any" value="30" id="draw"></label>
<div class="answer" id="usage" aria-live="polite"></div></div>
<p>These starting values are examples. One response carries all three sensors. Change <code>scan_interval</code> in the package in seconds. Check actual usage in Particle Console, including reconnects, keepalives, GPS, firmware downloads and other boards. Leave headroom below the <a href="https://docs.particle.io/notes/plans/">100 MB and 100,000 operation limits</a>.</p>
<p>Measure total input current over a representative day. An always-on development board can drain the auxiliary battery. Use bench power for these trials. A parked installation needs a low-voltage cutoff, automotive protection and tested current consumption. Keep the drive key with you.</p>
<p class="ref"><a href="https://docs.particle.io/reference/datasheets/m-series/muon-datasheet/">Muon peripherals</a> · <a href="https://github.com/rickkas7/QuectelGnssRK">Modem GPS</a> · <a href="https://www.ti.com/product/TMP112">Thermometer</a> · <a href="https://www.ti.com/product/INA226">Voltmeter</a> · <a href="https://docs.particle.io/getting-started/cloud/cloud-api/">Particle API</a></p>`;

export function monitorDemo() {
  const el = (id) => document.getElementById(id);
  for (const [trigger, target, on, off] of [
    ['withAir', 'air', '26.0 °C', '—'],
    ['withMeter', 'aux', '12.6 V', '—'],
    [
      'withGPS',
      'position',
      'Sample fix · Outdoors, 42 seconds. No location data collected.',
      'GPS idle · No coordinates requested.',
    ],
  ]) {
    const button = el(trigger);
    button.onclick = () => {
      const active = button.getAttribute('aria-pressed') !== 'true';
      button.setAttribute('aria-pressed', String(active));
      el(target).textContent = active ? on : off;
    };
  }
  const calculate = () => {
    const minutes = el('interval').valueAsNumber;
    const count = Math.ceil(43200 / minutes);
    const mb = (count * el('bytes').valueAsNumber) / 1e6;
    const ah = (el('draw').valueAsNumber * 168) / 1000;
    el('usage').textContent =
      Number.isFinite(mb + ah) && mb > 0 && ah >= 0
        ? 'Every ' +
          minutes +
          ' min · ' +
          count.toLocaleString('en-NZ') +
          ' reads and ' +
          mb.toFixed(2) +
          ' MB in 30 days. Parked draw uses ' +
          ah.toFixed(2) +
          ' Ah per week.' +
          (mb >= 100 ? ' Reads alone use the full free allowance.' : '')
        : 'Enter a positive byte count and a nonnegative current.';
  };
  el('budget').oninput = calculate;
  calculate();
}
