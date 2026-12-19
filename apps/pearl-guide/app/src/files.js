// Printable parts for Stage 0: Pearl v3.1, exported from the Blender model on 30 October 2026; the hatch was
// re-exported on 10 November 2026 with the power switch cradle (Pearl repo, design check of 9 November).
// Grams are a slicer estimate for PLA Matte without supports; weigh yours and compare.

export const STL = [
  { file: 'bench_gauge.stl', name: 'Fit gauge', qty: 1, grams: 2.5, note: 'Print first, flat without supports. Use the bench sheet to select the bore. Exclude from pod mass.' },
  { file: 'pearl_v3_1_shell.stl', name: 'Pod shell', qty: 1, grams: 6.3, note: 'Prints dome up with supports inside.' },
  { file: 'pearl_v3_1_pole_cap.stl', name: 'Pole cap', qty: 1, grams: 4.1, note: 'Socket down, dish up. Support the dish. Keep both slots clear.' },
  { file: 'bench_hatch.stl', name: 'Hatch', qty: 1, grams: 2.6, note: 'Print flat with the lip up. Leave the 8.9 × 4.1 mm recess empty.' },
  { file: 'pearl_v3_1_side_duct.stl', name: 'Side duct', qty: 2, grams: 1.2, note: '6 mm bore. Print one first. Larger bores on the bench sheet.' },
  { file: 'pearl_v3_1_lift_duct.stl', name: 'Lift duct', qty: 1, grams: 1.2, note: '6 mm bore. Larger bores on the bench sheet.' },
];

export const SETTINGS = [
  ['Printer', 'Bambu Lab P1S, 0.4 mm nozzle, textured PEI plate'],
  ['Filament', 'Use the preset for your spool. Reference masses use PLA Matte.'],
  ['Process', '0.12 mm Fine'],
  ['Wall generator', 'Arachne'],
  ['Supports', 'On, tree (auto), build plate only'],
  ['Orientation', 'As loaded. The files are already the right way up.'],
  ['Door', 'Open while it prints, so the extruder stays cool'],
];

export const PLATE_NOTE = 'Six pod parts plus a separate test gauge. Weights are estimates. Slice with your actual material.';
