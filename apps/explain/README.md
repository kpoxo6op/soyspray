# Explain catalog

One private site for the 3D guides: `https://explain.soyspray.vip` lists every guide
and chapter, `/assembly/` is the Soyrack assembly guide, `/crimping/` teaches crimping its
Ethernet leads (served by the assembly guide's image), `/pearl/` is the Pearl
guide, `/soldering/` teaches first joints (served by the Pearl image), and `/network/` explains the home network from zero (built into this image,
`app/network/`). It is served like the guides: a static image behind the private
`soyspray.vip` ingress, reachable over Tailscale split DNS and the LAN only. Do not
add a public DNS record or a tunnel for this host.

## How the paths work

This app serves the catalog page at `/` and the network explainer at `/network/`.
The Soyrack and Pearl guides keep their own images and Deployments. Each guide has a second Ingress, `ingress-explain.yaml`, for
`explain.soyspray.vip` with the path `/assembly` or `/pearl` (the assembly guide's also routes `/crimping`; Pearl's also routes `/soldering`). ingress-nginx merges
the three Ingresses into one server, with the certificate from this app's Ingress.
Each guide's `nginx.conf` strips its prefix, so `/pearl/app.js?v=…` is the same file
as `pearl.soyspray.vip/app.js?v=…`, and `/pearl` redirects to `/pearl/` so the page's
relative asset URLs resolve. `/soldering/` is a real folder in the Pearl image;
its prefix is retained and `/soldering` redirects to `/soldering/`.

The old hosts moved here for good: `assembly.soyspray.vip` answers with a 301 to
`/assembly/`, and `pearl.soyspray.vip` answers with a page that carries the reader's
ticks across before forwarding (see each guide's README). Because the guides share
an origin with the catalog, the catalog shows each guide's own Done ticks
(`pearl.stage0.done`, `explain.soldering.done`, `explain.network.done` in local storage).
Soldering chapter links use ids, such as `/soldering/#bench`; its Kit panel shares
`pearl.stage0.kit` with Pearl.

## RSA and HTTPS

The catalog and the RSA guide share a language preference. The RU or EN link
in the header remembers the choice in this browser. Share `/en/rsa/` or
`/ru/rsa/` with any scene hash to open that language directly. Switching
during a scene keeps its position, playback and experiment state. The catalog
has corresponding `/en/` and `/ru/` links. On a first visit the original
`/` opens in English and `/rsa/` opens in Russian.

Each scene plays once and holds
its result. Left and Right change scenes, Down and Up select actions, and Enter
activates them. Pause and replay are beneath the drawing. The scene menu offers
chapter links, optional notes and automatic advance after a 12-second hold.
Reduced motion shows the result immediately and offers a manual replay in phases.

The guide follows a full TLS 1.3 connection with X25519 and an RSA server
certificate. Small numbers illustrate the RSA signature and key exchange. The
certificate chapter at `/rsa/#root-ca` follows the server chain observed on
4 December 2026. The model's trust switch changes page state. Workplace scenes
show managed roots, TLS inspection and mutual TLS.

The opening byte example starts at `/ru/rsa/#bit-rule` or `/en/rsa/#bit-rule`.
The reader follows the same byte through XOR, transit and recovery, then sees
the same bit columns with a mask calculated from the page’s AES key and the
first GCM data counter ([NIST SP 800-38D, §7.1](https://doi.org/10.6028/NIST.SP.800-38D)).
The optional RSA signature arithmetic follows the main story.

The traffic scenes use Web Crypto AES-GCM with fresh local keys to illustrate
a one-byte record. The integrity experiment decrypts the original and a
one-bit modification with the same key and tag. The button on `/rsa/#reply`
fetches `/rsa/A` over the actual connection and checks its response body.
See [PKIX path validation](https://www.rfc-editor.org/rfc/rfc5280#section-6)
and [Let’s Encrypt’s chains](https://letsencrypt.org/certificates/).

The catalog reads the frame list from `app/rsa/story.js`. Use the Explain
build and release checks below. The protocol references are
[RFC 8446](https://www.rfc-editor.org/rfc/rfc8446#section-2) and
[RFC 8017](https://www.rfc-editor.org/rfc/rfc8017#section-8.1).

## Four dimensions

Open `/four-d/` for a 6 minute 24 second tour through the 120-cell, tesseract, 5-cell and 16-cell at 1080p60. Each flight crosses a face of a projected boundary cell. Reflections in its walls create the repeating corridors. A 30-second excursion then visits three vertices, edges or faces before two adjacent cells unfold around their shared gold face.

The corner map shows X/Z and Y/W views of the same scene. White marks the camera and its viewing direction. Gold tracks the entry doorway, the current landmark, then a corner on the moving teal room. Both panes use the original model coordinates. Their scales stay fixed within each shot.

The 3D projection permits several 4D positions for the same screen-space camera. For the fly-in, the map places the camera in the entry cell’s hyperplane. During the excursion it shares the landmark’s W coordinate. During the fold it lies in the stationary room’s hyperplane.

Click or press OK to pause, choose a shape or revisit one of its three landmarks. During flight, Left and Right seek five seconds. Up and Down change figures. The normal route honours reduced motion. `/four-d/?tour=1` starts the hands-free loop on the TV. Chapter hashes such as `#tesseract` start directly at a title.

The four source clips under `app/four-d/films/` are remuxed with FFmpeg during the Explain build into one revisioned, byte-seekable MP4. The player uses the native video decoder. Regenerate the clips with `python flight-render/render.py app/four-d/films` from this app's directory on a machine with EGL, ModernGL, NumPy, SciPy, Pillow, the DejaVu and Quicksand fonts, Node and FFmpeg. The source geometry and chapter timing are shared with the catalog. Promote and roll back using the existing Explain image workflow.

## Network explainer

`app/network/` is a 3D player in 16 chapters for someone who has never set up a
network: addresses and the router's jobs, the WAN line and NAT, the LAN cable and
Wi-Fi, the cluster's addresses, the pod network, how a name reaches a site,
Tailscale and today's firewalls (chapters 1 to 11, from the router's and cluster's
real settings, read on 15 Nov 2026), then proposals: subnets, rules between them,
how to get there, monitoring and other ideas (12 to 16). Captions follow the Pearl
guide's standards; every term is in the Words panel. `story.js` holds the chapters
as data, `scene.js` draws the network as plain blocks, and the player controls are
Pearl's. Nothing in it names the public address or the provider's prefix; a test
checks that every address in the story is private, Tailscale or a public resolver.

Performance follows the other guides: one animation frame at a time and none while
paused, every shader compiled behind the loading screen, lambert materials and no
shadows, packets and ruler ticks instanced, phones at 1.5× resolution stepping down
under load. `node tools/perf-audit.mjs` (with Playwright) measures it.

## UI SDK

The page is built with [UI SDK](https://ui-sdk.dev) (`@ui-sdk/web` and
`@ui-sdk/core`, pinned to `0.1.0-beta.2`, a beta whose APIs may change): its web
components for the search field, guide picker, Hide done switch, progress meters
and buttons, plus one custom primitive, `soy-chapter` (`app/src/chapter.js`), for a
chapter row with its link and Done toggle. The page creates the agent bridge at
`window.agent`. An agent in a browser can call `agent.snapshot()` to get every
component with its label, state and actions as JSON, and `agent.act({ steps })` to
change them, for example
`{ ref: "Strip 3 cm of jacket", action: "setDone", args: [true] }`, without
screenshots or clicks. Nothing on the page needs a person's confirmation, so the
bridge has no `allow` callback. Rows the filter hides carry `data-agent-hidden`, so
the bridge leaves them out as a screen reader does.

The chapter list is rendered into the HTML at build time from `app/data/guides.json`,
so it shows before the script runs. `node tools/extract-guides.mjs` (in `app/`, after
`npm ci` in both guide apps) regenerates that file from the guides' sources, and
`npm test` fails when it no longer matches them. Soldering is extracted from
`apps/pearl-guide/app/src/soldering/story.js`. Regenerate `guides.json` last, after
the content builder's final chapter changes; never hand-edit it.

## Checks

```sh
make -C apps/explain check   # npm ci in both guides, build, tests, kustomize
```

The image workflow also runs those tests against both guides' sources, so a guide
change that renames or adds a chapter fails here until `guides.json` is regenerated.
The guides' image workflows check the prefixed paths on their built images.

The script is 126 KB, 45 KB gzipped, almost all of it UI SDK; the same page with
native controls is 7 KB. The page is text, so this costs a few milliseconds of parse
on a phone and nothing on the guides themselves, which load their own scripts.

`tools/agent-bench/` holds the agent comparison: `node build.mjs --plain` writes the
native-control twin to `dist-plain/` (never shipped), `server.mjs` opens either page
in Chromium for one agent run and logs every call. See the report in
`docs/ui-sdk-report.md`.

## Deploy and roll back

The first merge does not register this app with Argo. Merging a change under `app/`,
`Dockerfile`, `nginx.conf` or `.dockerignore` builds and tests the image, publishes it
and opens a draft promotion PR that pins the digest in `manifests/deployment.yaml`.
After the first promotion merges, a separate PR adds `../apps/explain/argocd` to
`argocd/kustomization.yaml`. Merge the guides' promotions only after
`explain.soyspray.vip/` and `/network/` load: those images both serve the prefixed
paths and turn the old hosts into redirects to this site. Until then the old hosts
keep serving the guides as before. Roll back by reverting a promotion.

Check the Application is Synced and Healthy, that `/`, `/network/`,
`/assembly/#ethernet`, `/crimping/#crimp-plan`, `/soldering/#bench` and `/pearl/#print` load from a tailnet device, that
`assembly.soyspray.vip/#ethernet` and `pearl.soyspray.vip/#print` land on those, and that public DNS has no record for
`explain.soyspray.vip`. The app stores nothing and needs no backup.

For the soldering release, promote the Pearl image first and verify `/soldering/`
loads before promoting this catalog image. Check a Soldering Done tick appears in
the catalog. Roll back in the reverse order: catalog first, Pearl second.

## OpenShift

Open `/openshift/` to choose a subject or resume the last page. The capacity
chapters follow a parcel service through placement and retirement. Open
`/openshift/#vulnerabilities` for the security chapters, from scanner coverage
and vendor advisories to approved platform fixes and verification. Change review
covers the evidence used to decide whether to repeat a rollout.

Each chapter has three illustrated steps followed by a separate question.
Reading notes contain terms, a spoken explanation and references for that
chapter. The language switch preserves the step. The reader follows the
device's colour preference and shares completion ticks with the catalog.

A personal reading link may also open an encrypted supplement. The optional
Secret contains ciphertext only. The browser reads the key from the URL
fragment and removes the fragment before fetching the file. Keep the personal
link in private storage. Supply the envelope with `apps/explain/personal-pages.yml`
and the controller-side variable `explain_personal_envelope`. The regular
course runs independently of this supplement.

## Platform fieldwork

Open `/fieldwork/` for the continuous Soyspray review. Playback loops after the
handover. Scroll or tap to stop it, then use Play or Space to resume. Chapter
links (unless explicitly opened with `?tour=1`), `?tour=0`, `?interview=1` and reduced motion start with manual scrolling.
Each terminal replays a saved transcript locally. The page never opens a shell
or connects to the Kubernetes API.

Use `/fieldwork/guide.html` for the separate exercises. Unpack the download and
run `./review scope` with Python 3.11 or newer. `./review followup --live` repeats
the recorded Prometheus queries through kubectl while the samples are retained.
The simulated OpenShift exercises need no cluster. To check a release, replay a
terminal, check the node diagram and verify the guide download and dashboard
pairs on a narrow screen as well as a TV.

The fieldwork report loads each historical panel in a same-origin Grafana viewer
at `/fieldwork/grafana/`. Its init container extracts the dashboard definitions
and captured-data source from the deployed report. The viewer has no persistent
database, cluster credentials or outbound network access. The guide keeps the
links to the monitoring instance. A direct report visit starts the scroll;
`?tour=0` opens it for manual reading.

The main report follows the Memes CPU reservation and domain-health policy change. In the practice kit, run `./review cpu` and `./review policy` to compare the recorded outcomes.

The kit's `renovate-replay/` holds a minimal input, the current image reference
and selected fields from the Renovate 42.99.0 lookup. Run
`renovate --platform=local --dry-run=lookup` there to repeat the version lookup.
It needs registry access. The original change predates the replay. No update bot
or scanner is installed in the cluster by this guide.

## Prius remote start

Open `/prius/` for the ZVW30 fit enquiry and parked-session simulator.
Try signal loss before confirmation and driver takeover after READY. Neither
path should offer another vehicle command. The page has no control endpoint.
Edit `app/prius/chapters.json` and regenerate the catalog as above.

At `/prius/#monitor`, try sample readings and compare data and power budgets.
The download contains standalone Muon telemetry, a modem GPS dependency
and a Home Assistant example. Keep device credentials out of this tree.
Check missing sensors, the demo, chapter links on mobile and the archive.
Hardware and target builds require separate bench verification.

The solar package experiment is separate at `/prius/solar.html`. Keep the
drive key with the operator. Check the supervised dock demo, wrong codes
and expiry. Rebuild the layout in `app/prius/kit/` with
`openscad --export-format binstl -o dock.stl dock.scad`.

## Posture

The image also carries an isolated recording app for the existing single-user
Authentik route at https://gi.soyspray.vip/posture/. Only the posture process
serves these assets. The catalog's nginx document root excludes them.
Use Chrome and a camera exposed to the browser. Check the speaker, framing
and floor marks in Draft. Capture a Baseline before using Follow-up. There
is no automatic form scoring. Frame labels follow the prompts, so review
each take before relying on it. Use History to compare, log, or explicitly
export files. Browser capture has no persistent client store. Closing the
tab before save confirmation can lose the take. Requests are limited to
512 MiB. Retry after an ambiguous response can create a second entry.

Build and test with the catalog commands. Rebuild spoken cues with
`cd app/posture && sh voice.sh` (espeak-ng and ffmpeg). For a smoke check,
verify anonymous requests enter sign-in. In an authenticated browser record
a draft, reload, replay the video and check all four frames. The server
requires the ingress identity header and same-origin writes. Keep its port
restricted to ingress-nginx. Each successful request appends a directory
under /archive with entry.json and any media. Protect the claim on rollback.
Cluster persistence alone does not provide a verified backup.

The live claim is posture-sessions (1 GiB for draft use). Check free space
before a series. Expand through review when scheduling capacity permits.
The initial posture-archive claim never mounted and remains protected.
Do not change cluster reservations or retire either claim during rollout.

The optional camera host uses a separate client identity. The recorder
checks ingress-nginx's successful TLS verification and matches the client
certificate to the mounted public leaf. The GI route continues to require
Authentik. Each host accepts writes only from its own origin. Keep the
NetworkPolicy limited to ingress-nginx and never publish the backend port.
Run `python -m pytest tests/test_posture_identity.py` from the repository
root to check identity separation, missing trust inputs and archive writes.

### Camera device access

The private host https://posture.soyspray.vip/posture/ requires mutual TLS.
Its service selects only recorder pods that support device verification.
Keep the private client key in the camera browser profile. Do not trust
the device issuer for server certificates. Place the dedicated issuer and
leaf public PEM files in the controller's private posture directory as
`client-ca.crt` and `client.crt`. With the repository environment active run
`ansible-playbook -i inventory/soycluster/hosts.yml --become --become-user=root --user ubuntu apps/explain/posture-trust.yml`.
The playbook refuses replacement of a different identity. Missing trust
must deny device access and leave the GI entry usable. Verify both the
signed-in GI path and a client-authenticated history read, plus rejection
without a certificate. Revoke by removing the device ingress and service
through Git before retiring or rotating the trust input. Roll back the
device service and pod label together with the digest.

## Balloon stand

Open /balloons/ on a WebGL2 device. Select a tube group, rotate with a drag,
pinch to zoom and use the slider to inspect each joint. The illustrated layout
uses three six-socket hubs. Lengths are relative and colours identify parts.
