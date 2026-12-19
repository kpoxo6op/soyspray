// Stage 0 shopping list. Everything in "On your bench" came from AliExpress, except the Jaycar resistors and white
// heatshrink (bought by 21 November 2026, filmed on Boris's table). AliExpress items came (orders of 1 November 2026, all arrived
// by 20 November); it carries no price, and its links are searches for buying another. In "Supplies", the Jaycar
// and PB Tech prices were read on their NZ sites on 20 November 2026 (the switch moved from AliExpress to Jaycar that
// day so it does not take two more weeks), the Spotlight helium price on 31 October 2026, the TH1981 third hand on 1 November 2026.
// Item ids are the keys of the Kit ticks (pearl.stage0.kit), shared with the soldering page: keep an id when the role
// stays the same. `station` is the soldering iron, now the CXG pen iron, so a tick made for the iron still counts.

export const CHECKED = '21 Nov 2026';

const ali = (q) => `https://www.aliexpress.com/w/wholesale-${q.trim().replace(/\s+/g, '-')}.html`;
const jaycar = (code) => `https://www.jaycar.co.nz/p/${code}`;
const byPost = ([id, name, why, search]) => ({ id, name, why, shop: 'AliExpress', url: ali(search) });

export const GROUPS = [
  {
    id: 'post',
    title: 'On your bench',
    when: 'Tick each item you have.',
    items: [
      ['station', 'CXG E60WT pen-style soldering iron, 60 W', 'Set 330 °C with the buttons on the handle. Park it in the metal stand.', 'cxg e60wt soldering iron'],
      ['solder', 'JCD solder, 0.8 mm, 50 g', 'Check alloy on the reel. Treat it as leaded, extract fumes and wash hands after.', 'jcd 60 40 rosin core solder 0.8mm 50g'],
      ['flux', 'Flux pen', 'Check the label for electronics use. Inspect wetting and bridges after cooling.', 'solder flux pen'],
      ['braid', 'Desolder braid, 1.5 mm', 'Soaks up bridges and extra solder.', 'desolder braid 1.5mm'],
      ['multimeter', 'ANENG M126 multimeter', 'Its beep checks joints and bridges. Volts check the battery lead.', 'aneng m126 multimeter'],
      ['cutters', 'PLATO 170 flush cutters', 'Cuts legs level with the joint, flat side down.', 'plato 170 flush cutter'],
      ['tweezers', 'ESD tweezers, set of 6', 'Hold a small wire on a pad. Use the fine straight pair.', 'esd tweezers set 6'],
      ['arms', '4 magnetic helping-hand arms, no base', 'Use the TH1981 holder instead.', 'magnetic helping hands 4 arm soldering'],
      ['practice', 'Traffic-light learn-to-solder kit', 'Your first through-hole joints, and it lights up when they are right.', 'traffic light diy soldering practice kit'],
      ['heatshrink', 'Heatshrink assortment, 127 pieces', 'Covers a splice. Use the thinnest size.', 'heat shrink tubing assortment 127 pcs'],
      ['mat', 'Silicone bench mat', 'A heatproof surface that grips parts.', 'silicone soldering mat'],
      ['stripper', 'Pro’sKit 8PK-3001D precision wire stripper', 'Strips 28 AWG without cutting the strands.', 'proskit 8pk-3001d wire stripper'],
      ['wire', '28 AWG silicone wire, five colours, 5 m each', 'Pearl’s wire. Soft, and the insulation does not melt back.', '28awg silicone wire 5 colors'],
      ['jst', 'JST-PH 2.0 two-pin leads, plugs and sockets, 10 pairs', 'Keep leads unplugged. Check pin order before any later use.', 'jst ph 2.0 2 pin male female cable 10 pairs'],
      ['drivers', 'DRV8833 motor driver boards, 5', 'Use one for pad practice. Map the actual modules before considering powered use.', 'drv8833 motor driver module'],
      ['battery', '502030 1S LiPo, 300 mAh, JST-PH 2.0 plug', 'PUJIMAX. Leave disconnected. Protection, polarity, current limits and charging are unverified.', '502030 3.7v 300mah lipo protection jst ph 2.0'],
      ['scale', 'Pocket scale, 200 g × 0.01 g', 'Weighs prints, lift and thrust. Calibrate it with its weight first.', '0.01g pocket scale 200g calibration weight'],
      ['balloons', '32-inch 4D round foil balloons, white, 5', 'Pearl’s orb. About 56 to 60 cm across when full.', '32 inch 4d round foil balloon white'],
      ['motors', '0610 coreless motors (6 × 10 mm, 3.7 V), 4', 'Use one for fit only. Confirm actual can, shaft, lead length and rating.', '0610 coreless motor 6x10mm 3.7v'],
      ['props', 'Gemfan 1219 props, 31 mm 3-blade, 0.8 mm hole', 'Four red pairs. Keep bagged until shaft size, retention and direction are verified.', 'gemfan 1219 31mm 3 blade propeller 0.8mm'],
    ].map(byPost).concat([
      { id: 'third_hand', name: 'Four-clip PCB holder', code: 'TH1981', why: 'Two clips hold opposite bare edges of the board above the mat.', shop: 'Jaycar', url: jaycar('TH1981') },
      { id: 'resistors', name: '10 kΩ resistors, pack of 8', code: 'RR0596', why: 'Two make the battery divider you check with the meter.', shop: 'Jaycar', url: jaycar('RR0596') },
      { id: 'sleeve', name: '1.5 mm white heatshrink', code: 'WH5570', why: 'Sleeves Pearl’s red and blue motor leads so they disappear on the white pod.', shop: 'Jaycar', url: jaycar('WH5570') },
    ]),
  },
  {
    id: 'buy',
    title: 'Supplies',
    when: 'Wear eye protection for soldering and cutting. Helium is optional.',
    items: [
      { id: 'glasses', name: 'Wrap-around clear safety glasses', code: 'TH3002', why: 'Solder and cut legs can flick. Wear them whenever the iron is hot.', shop: 'Jaycar', url: jaycar('TH3002'), price: 5.9 },
      { id: 'switch', name: 'SPDT micro slide switches, 2', code: 'SS0834', why: 'Skip. Listed width 10 mm exceeds the 8.9 mm recess. No motor-load approval.', shop: 'Jaycar', url: jaycar('SS0834'), price: 6 },
      { id: 'helium', name: 'Alpen Jumbo helium balloon tank', why: 'Optional. Check the actual gas label. Measure lift on the filled orb.', shop: 'Spotlight', url: 'https://www.spotlightstores.com/en-nz/p/alpen-jumbo-helium-balloon-tank/BP80530768-blue', price: 85 },
      { id: 'filament', name: 'Bambu Lab PLA Matte, Ivory White, 1 kg', code: 'INKBAM0052', why: 'Matte white hides layer lines and lets less light through.', shop: 'PB Tech', url: 'https://www.pbtech.co.nz/product/INKBAM0052/Bambu-Lab-PLA-Matte-Filament---Ivory-White-1kg---1', price: 40 },
    ],
  },
  {
    id: 'home',
    title: 'From home',
    when: 'For support, cleaning and measurement.',
    items: [
      { id: 'coins', name: 'Coins: six $2 and four 10c', why: '$2 weighs 10 g and 10c weighs 3.3 g: handy test weights.' },
      { id: 'cup', name: 'A paper cup and sewing thread', why: 'For the lift test.' },
      { id: 'tape', name: 'Tape measure, masking tape, a small block of foam or wood', why: 'For measuring the orb and the thrust test.' },
      { id: 'stand', name: 'Metal soldering iron stand', why: 'Check the cold iron sits securely with its tip clear.' },
      { id: 'sponge', name: 'Tip-cleaning sponge', why: 'Dampen and wring it out, then place it in the holder tray.' },
    ],
  },
];

export function totals() {
  const by = {};
  let all = 0;
  let est = false;
  for (const g of GROUPS) {
    by[g.id] = g.items.reduce((s, i) => s + (i.price || 0), 0);
    all += by[g.id];
    est ||= g.items.some((i) => i.est);
  }
  return { by, all, est };
}

export const money = (n) => `$${n.toFixed(2).replace(/\.00$/, '')}`;

export const KIT = {
  title: 'Assembly kit',
  lede: 'Start with the meter, two 10 kΩ resistors and scrap wire. Keep the battery disconnected.',
  groups: GROUPS.map(group => ({
    ...group,
    items: group.items.filter(item => !['practice', 'arms', 'switch', 'filament'].includes(item.id))
      .map(({id,name,why,code}) => id==='station'?
        {id:'adjustable',name:'Temperature-controlled soldering iron',why:'Match the tip and temperature to the solder and the iron manual.'}:
        {id,name:code?name+' · '+code:name,why:({
          multimeter:'Black COM and red INPUT. Use automatic resistance on disconnected parts.',
          wire:'Measure each path with the hatch open. Test the stripper on scrap.',
          resistors:'Use two for the isolated divider.',
          sleeve:'Check the fit over a cold sample. Keep sleeves outside the arm.',
          motors:'Three positions and one spare. Verify can, shaft, lead reach and limits.',
          balloons:'Use one orb. Measure its actual width and net lift.',
        })[id] || why}),
  })),
};
