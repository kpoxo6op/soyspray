# Pearl guide

Private build guide for Pearl, the indoor helium camera robot, served at
`https://explain.soyspray.vip/pearl/` beside the other guides (`apps/explain`): a
static image behind the private `soyspray.vip` ingress, reachable over Tailscale
split DNS and the LAN only. Do not add a public DNS record or a tunnel for it.

`pearl.soyspray.vip` moved there for good on 15 Nov 2026. Its page now answers
with `public/moved.html`, which reads the reader's ticks on the old host (they are
stored per site), sends them to `/pearl/?carry=…` with the chapter in the hash,
and the guide merges them (`adoptCarried` in `app/src/sheets.js`); every other
old path is a 301 to the same path under `/pearl/`, except `/soldering/`,
which redirects to `https://explain.soyspray.vip/soldering/`. Keep `manifests/ingress.yaml`
and its certificate so old links keep landing on the redirect.

Stage 0 is a 3D player in seven chapters: meet Pearl, buy the kit, load the
printer (about 2 m of leftover PETG through Boris's Bambu Lab P1S, and a first
side duct), print the pod, solder the switched lead (it points to the soldering
page first, then solders Pearl's power switch and its 2 × 10 kΩ battery divider
into a battery lead, checked on the meter, once those parts arrive),
float the first orb (lift test, with the pod's margin) and spin a fan (thrust
test). It follows the Pearl repository's v3.1 design as of its 9 Nov 2026 design
check: switch cradle on the hatch, 10 kΩ divider on D10, slicer print weight in
the sums. Its staged path follows `docs/SIMULATION_AND_BUILD_PATH.md` there. Kit lists every part with its shop, link and price;
Files serves the printable STLs with the slicer settings. `#files`, `#kit` or
`#chapters` in the address opens that panel. Ticks in Kit and Chapters stay in
the reader's browser. The app stores nothing and needs no backup.

## Traffic light on the bench

Open `/soldering/` for the four-post crossing in the original Explain player.
The model uses the kit's digit lead pitch to register both surfaces of the
post. Four photographs supply the solder mask and silkscreen of the two boards.
Parts, holes, tools, clips and joints are separate 3D geometry.
The [seller manual](https://ae-pic-a1.aliexpress-media.com/kf/S23969b09691d4e61ad9e046b9fb7a3465.pdf)
belongs to the [Micro USB DIY variant](https://www.aliexpress.com/item/1005010493148502.html).
Pages 14 and 17 show the fitted resistors. Page 1 repeats a value and page 10
uses a Type-C symbol. Verify loose resistor values with the meter and use the
actual two-contact Micro USB footprint. Power and timing can be verified only
after physical assembly.

## Soldering and shared controls

`https://explain.soyspray.vip/soldering/?film` shows how to assemble the traffic-light kit.
It builds from `app/src/soldering-main.js` and the content in `app/src/soldering/`.
Its folder ships only `data/bench.glb`, its own Draco decoder and revisioned JS/CSS;
there is no Files panel. A null kit omits the Kit button and dialog.

The Sony uses Full HD H.264 at 24 fps for the crossing. Use `?cinema=1` to select the same decoder path in any browser. To rebuild those films, serve the built app and run `node tools/render-crossing.mjs http://localhost:4173/soldering/` from `app/` with Playwright, Chrome and FFmpeg available.

In chapter four (`/soldering/#base`), the [Goot TS1430](https://www.jaycar.co.nz/goot-240v-15w-240v-soldering-iron/p/TS1430)
takes a [TS1434](https://www.jaycar.co.nz/0-3mm-conical-tip-to-suit-ts1430-goot-iron/p/TS1434)
for the U1 close-ups. The cold change illustrates the [PX-2 arrangement](https://opttools.ru/file/goot_katalog_42_2008_rus.pdf#page=27).
Check the actual collar and leaflet before disassembly. Follow the labels on the
0.5 mm and 0.3 mm tips through the exchange. The [#951 marker](https://ae-pic-a1.aliexpress-media.com/kf/S811ce265e14c43a38a8772e730df3c7bn.jpg)
is modelled from the listing. The amber tint makes the thin film of
[flux](https://www.chemtronics.com/essential-guide-to-flux-for-soldering-electronics)
visible on the pads. The wetting and
[drag pass](https://www.hakko.com/english/support/maintenance/detail.php?seq=171)
are illustrations. Use the normal-speed replay for the order of contact and release.
To rebuild this chapter alone, append `base` to the render command above.
Check the nose against the toe and pad, the wick lifting with the iron and
the return to the opening shot in both player modes. Regenerate the Explain
catalog when the duration changes.

Chapter two shows the two sockets and SEL button on the [ANENG M126 front panel](https://ae-pic-a1.aliexpress-media.com/kf/S30b92a1e0c044c24918e26301f6dcbfd3.jpg).
It demonstrates the AUTO-mode probe check, the two continuity measurements on the bare post, and sorting loose resistors by the displayed units.

All seven chapters follow the traffic-light build. The original soldering lessons
are preserved in `app/src/soldering/pearl-lessons.js` with their `app/films/ch*.mp4`
footage for future edits. Only the crossing chapters enter playback and the catalog.

On the soldering page the film fills the player, with step captions over the picture. During playback the header and transport hide after inactivity. Move the pointer or use the remote to bring them back.

Both pages accept `#<chapter-id>`, `#t=<seconds>`, `#chapters`, `#kit` and
`#t=<seconds>&kit` on load and when the hash changes. Pearl also accepts `#files`.
Playback writes `#t=` so a reload restores that position. Looping pages start playing
from restored times and chapter links; Pearl keeps restored positions paused by default.
Panel links and reduced motion suppress autoplay. Beat links appear below the caption.
Soldering Done ticks use `explain.soldering.done`; Pearl keeps `pearl.stage0.done`.
Both Kit panels use `pearl.stage0.kit`. Only Pearl adopts carried old-host ticks.

A canvas click or tap toggles playback; a drag of 6 px or more, a pinch, or the
second click of a double click does not. Space/K toggles play, arrows seek or step
chapters, R rewinds, V resets the view and F toggles full screen. Media keys support
PlayPause, Play, Pause, Stop (pause and return to the start), TrackNext,
TrackPrevious, FastForward (+10 seconds) and Rewind (−10 seconds).

Soldering repeats the current chapter from its first frame. Choose another chapter
or seek into it to switch the repeat target. `?loop=0` plays through the guide.
Pearl only repeats the full timeline when opened with `?loop=1`. Reduced motion
disables automatic repeats.

## Source

- `app/src/story.js`: chapters, beats, captions, camera and animation.
- `app/src/kit.js`, `app/src/files.js`: shopping list and print files. Prices
  were read on the shops' NZ sites on the date in `kit.js`; recheck before buying.
- `app/src/p1s.js`: the P1S drawn in code at its real size, with what the
  loading chapter moves (door, toolhead, bed, screen, PTFE tube, the PETG coil).
  The layout follows Bambu's P1S photos; the steps follow Bambu's P1 wiki;
  temperatures are Bambu Studio presets; lengths come from slicing the real STL
  in Bambu Studio 2.8.2.
- `app/data/*.glb`, `app/files/*.stl`: exported from the Pearl repository with
  `pearl-v3/scripts/export_web_v3.py`. Re-export there and copy here when the
  design changes; never edit the models here.
- `STANDARDS.md`: the visual, writing and teaching rules for every stage.

## Performance

Shaders compile behind the loading screen (`warmUp` in `app/src/boot.js`); actors change material state only when
their opacity changes (`Actor.commit`); the pod's insides draw only while the hatch is open. Phones render at up
to 1.5x and `Stage.adapt` lowers the resolution when frames run slow; desktops start at up to 2x.

`app/src/loop.js` runs the player: one animation-frame callback per displayed frame, however often the player
or the camera asks for one. After a build, run these in `app/`:

```sh
PLAYWRIGHT_PATH=<playwright> node tools/perf-audit.mjs --page soldering --max-frame-requests 1 --max-new-programs 0 --max-draw-calls 240 --max-programs 21 --max-triangles 150000
PLAYWRIGHT_PATH=<playwright> node tools/perf-audit.mjs --max-frame-requests 1 --max-new-programs 0 --max-draw-calls 280 --max-programs 23 --max-triangles 160000
```

The audit serves each page independently in headless Chromium and reports per-chapter
triangles and draw calls, programs at ready, late compiles and frame requests. It
requires Playwright with Chromium and a local port; it is not part of `npm test`.

## Checks

```sh
make -C apps/pearl-guide check   # npm ci, build, content/kit/build tests, kustomize
```

`npm test` enforces the machine-checkable writing rules (plain words, caption
length against reading time, checkpoints) and that the build ships every model,
decoder and print file with content revisions. Review each new beat by eye at
1440×900, 390×844 and 960×540 before merging; the tests cannot judge framing.

## Deploy and roll back

Merging a change under `app/`, `Dockerfile`, `nginx.conf` or `.dockerignore`
builds and tests the image, publishes it to GHCR and opens a draft promotion PR
that pins the digest in `manifests/deployment.yaml`. The running site changes
only when that promotion merges and Argo CD syncs. Roll back by reverting the
promotion. Check the Application is Synced and Healthy, the page and models load
from a tailnet device at `explain.soyspray.vip/pearl/` and `/soldering/`, `pearl.soyspray.vip`
forwards there with its ticks, and public DNS has no record for either host.

`nginx.conf` serves the gzip copy the image build stores beside every script, model, decoder and print file,
caches URLs that carry a content revision (`?v=`) for a year and has the page itself checked on every visit.
The image workflow checks those headers on the built image.

For the soldering rollout, promote this image before the catalog image so chapter
links have a destination. Regenerate the catalog's `data/guides.json` only after
the content builder's last chapter change. Roll back the catalog promotion first,
then this image; the `/soldering` ingress may remain and return 404.
