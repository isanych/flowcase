# AGENTS.md

## Current scope

This repository was extended to support two container desktop runtime profiles:

- `flowcase` - legacy/native Flowcase desktop images
- `kasm` - Kasm-style images such as `docker.qac.perforce.com/ubuntu-resolute-desktop`

The active production path in this repo is still the **Python/Flask** app (`docker-compose.yml`, `web.Dockerfile`, `routes/*.py`). Go files were kept in sync where practical, but the live behavior currently comes from Python.

## What is implemented

### Runtime compatibility

- Droplets now support:
  - `container_runtime_profile`
  - `container_home_path`
- Existing installs are backfilled at startup.
- Kasm runtime uses:
  - home path `/home/kasm-user`
  - larger `/dev/shm` (`512m`)
  - proxy username `kasm_user` instead of `flowcase_user`

### Kasm startup handling

Flowcase now starts Kasm containers with a compatibility wrapper that:

1. Removes unsupported KasmVNC config keys from `/etc/kasmvnc/kasmvnc.yaml`
2. Removes `videoCodec` overrides that caused bad client paths in some browser contexts
3. Writes the requested resolution to `/home/kasm-user/.vnc/kasmvnc.yaml`
4. Forces `encoding.compare_framebuffer: off`
5. Schedules an `xrefresh -root` repaint after startup
6. Drops back from root to `kasm-user`

### Proxy / browser integration

- nginx auth for Kasm sessions uses `kasm_user:<auth_token>`
- Kasm websocket path is emitted without a leading slash
- Desktop page assets are cache-busted
- Kasm loading-screen handling was adjusted so Flowcase does not treat plain `KasmVNC` title presence as a successful connection

### Restart cleanup hardening

Startup cleanup now removes:

- stale per-session nginx configs
- stale DB session records whose `flowcase_generated_*` container no longer exists

This prevents nginx crash loops and `404 page not found` / broken restart states caused by dead session leftovers.

## Important files

### Python runtime path

- `utils/container_runtime.py`
  - main Kasm policy file
  - startup wrapper
  - runtime normalization
  - proxy username selection
- `routes/droplet.py`
  - session creation
  - nginx config generation
  - droplet page rendering
- `static/js/droplet/main.js`
  - iframe URL generation
  - Kasm websocket path
  - loading-screen / connection logic
- `templates/droplet.html`
  - top-level desktop page
- `utils/docker.py`
  - restart cleanup of dead sessions/nginx configs
- `run.py`
  - now runs Docker cleanup during startup

### Go parity

- `internal/droplet/spawn.go`
- `internal/droplet/spawn_test.go`
- `internal/nginx/render.go`
- `internal/nginx/render_test.go`

## Kasm black canvas / "stuck on Starting" — RESOLVED (2026-05-29)

Two root causes, both now fixed: a broken KasmVNC build in the image, and a
missing cross-origin-isolation requirement that KasmVNC 1.3.4 introduced.

> Earlier revisions of this file blamed first `resize=remote`, then a generic
> "server-side defect". Both were incomplete. The accurate story is below.

### Root cause 1 — KasmVNC version in the image

The `ubuntu-resolute-desktop` image was first built with **KasmVNC 1.4.2**
(custom `kasmvncbuilder:resolute` build). 1.4.2 in that build sends **zero**
framebuffer updates to interactive clients:

```
EncodeManager: Framebuffer updates: 0 / Total: 0 rects, 0 pixels
ComparingUpdateTracker: 0 pixels in / 0 pixels out
```

(The `get_screenshot` HTTP API still works because it reads the framebuffer
directly, bypassing the RFB encode path — which is why dashboard previews looked
fine while the live session was black.)

The working Flowcase-native images use **KasmVNC 1.3.3**. Rebuilding the image
with **KasmVNC 1.3.4** (built for Ubuntu 26.04 / resolute) fixes frame delivery.
The image now ships 1.3.4 via the `core-ubuntu-resolute` base.

### Root cause 2 — cross-origin isolation (SharedArrayBuffer)

KasmVNC 1.3.4 / 1.4.x decode frames in a worker backed by `SharedArrayBuffer`,
which the browser only exposes when the page is **cross-origin isolated**. The
embedded KasmVNC client sends `COOP: same-origin` + `COEP: require-corp`, but
isolation also requires the **top-level Flowcase droplet page** to send them.
Without that, `SharedArrayBuffer` is `undefined`, the decoder never starts, the
client never requests frames, and the session is black / stuck on "Starting".

Fix: `routes/droplet.py` sets `Cross-Origin-Opener-Policy: same-origin` +
`Cross-Origin-Embedder-Policy: require-corp` on `/droplet/<id>` for the Kasm
runtime, and `templates/droplet.html` loads the cdnjs Font Awesome stylesheet
with `crossorigin="anonymous"` so it isn't blocked under `require-corp`.

### Flowcase changes that make Kasm work

1. **`routes/droplet.py`** — COOP/COEP on the droplet page (kasm runtime only;
   guacamole/native iframes are left untouched). Required for SharedArrayBuffer.
2. **`templates/droplet.html`** — `crossorigin="anonymous"` on the CDN stylesheet.
3. **`utils/container_runtime.py`** — the Kasm startup wrapper no longer strips
   `videoCodec` / `allow_environment_variables` and no longer forces
   `compare_framebuffer: off` (all 1.4.2-era mitigations). On 1.3.4, stripping
   `videoCodec` launches Xvnc with **no encoder → 0 frames → black**. The wrapper
   now only writes the requested resolution into `~/.vnc/kasmvnc.yaml` (env is
   lost across `su`, so this is how the geometry is applied) and runs the normal
   startup chain + a one-shot `xrefresh`.
4. **`static/js/droplet/main.js`** — `resize=scale` for the Kasm runtime
   (`scaleViewport=true`, no server-side resize), `remote` for native.

### Verified end to end

Fresh session on the rebuilt image: droplet page returns
`COOP=same-origin COEP=require-corp`; container runs with `videoCodec auto` and
`geometry 1280x720`; nginx config valid + per-session conf loaded; the desktop
renders fully in the browser.

### Operational notes

The interactive (RFB) path and the `get_screenshot` API are independent — a
working dashboard preview does **not** prove the live session works; always test
a real `/droplet/<id>` page on a freshly created session.

Static JS/templates and Python are baked into the `flowcaseweb/flowcase` image,
so prod must be rebuilt to pick up these changes:
`docker compose up -d --build web`.

A per-session nginx config that references a container which has died abnormally
(crash / direct `docker rm`, i.e. not through the destroy endpoint) makes
`nginx -s reload` fail (`host not found in upstream`), which blocks *new*
sessions from loading and looks like "stuck on Starting". Orphaned configs are
cleaned on web startup (`cleanup_nginx_configs`); a crashed session may need a
web restart (or manual conf removal) to clear.

## Troubleshooting already tried

These steps were already implemented or tested and should **not** be repeated blindly:

1. Added Kasm runtime profile and home-path support
2. Increased Kasm `/dev/shm`
3. Patched unsupported `allow_environment_variables_to_override_config_settings`
4. Fixed Python Docker SDK command quoting for the Kasm startup wrapper
5. Switched nginx auth from `flowcase_user` to `kasm_user`
6. Fixed Kasm websocket path so it does not become `//desktop/...`
7. Added cache-busting and loading-screen fallbacks in the browser
8. Tried `resize=scale` once (reverted to `resize=remote`) — this was actually
   the correct direction; reverting it is what left the bug in place. See the
   "Resolved issue" section above.
9. Fixed resolution propagation by writing `desktop.resolution` into `~/.vnc/kasmvnc.yaml`
10. Investigated and mitigated KasmVNC invalid pixel format / codec path issues
11. Removed `videoCodec` overrides from Kasm config
12. Temporarily tried `kasmvnc_mode_preference=image`
13. Forced framebuffer repaint with `xrefresh -root`
14. Disabled framebuffer comparison with `encoding.compare_framebuffer: off`
15. Hardened restart cleanup so stale nginx configs / stale session DB rows do not survive restart

## Observations from prior debugging

- Dashboard preview uses:
  - `/desktop/<id>/vnc/api/get_screenshot?...`
- Connected session uses:
  - `/droplet/<id>` -> embedded `/desktop/<id>/vnc/vnc.html?...`
- Preview success does **not** prove the interactive client path is healthy.
- Older Kasm sessions do **not** pick up startup-wrapper changes. Recreate the session after any Kasm startup fix.
- Flowcase-native images worked as a control case.
- In at least one debugging phase, Opera was polling screenshot endpoints from the dashboard without actually opening the fresh `/droplet/<id>` page that contained the latest fixes.

## Recommended next troubleshooting steps

1. **Create a brand-new Kasm session**
   - Do not reuse an older session.
   - Confirm the browser actually requests `/droplet/<new-id>`.

2. **Correlate browser action with logs**
   - `docker logs --since 10m flowcase-nginx | grep '<instance-id>'`
   - `docker logs --since 10m flowcase-web | grep '<instance-id>'`
   - `docker logs --since 10m flowcase_generated_<instance-id> | tail -n 200`

3. **Verify the session really got the Kasm startup config**
   ```bash
   docker exec flowcase_generated_<instance-id> sh -lc '
     echo "VNC_RESOLUTION=$VNC_RESOLUTION"
     echo "--- ~/.vnc/kasmvnc.yaml ---"
     cat /home/kasm-user/.vnc/kasmvnc.yaml
     echo "--- xrandr ---"
     DISPLAY=:1 xrandr --current | sed -n "1,3p"
     echo "--- Xvnc ---"
     ps -ef | grep -m1 Xvnc
   '
   ```

4. **Check whether the browser opened the dashboard preview only**
   - If logs show only `/api/get_screenshot`, the interactive session was not actually tested.

5. **If a fresh session is still black / stuck on Starting** — work the two
   resolved root causes (see "Kasm black canvas — RESOLVED"):
   - **KasmVNC version.** Confirm the image runs KasmVNC **1.3.4**
     (`dpkg -l | grep kasmvnc`). 1.4.2 sends 0 framebuffer updates. Check the
     session log for `EncodeManager: Framebuffer updates: 0`.
   - **Cross-origin isolation.** In the browser console on `/droplet/<id>`,
     `self.crossOriginIsolated` must be `true` and `SharedArrayBuffer` defined.
     If false, the droplet page is missing `COOP: same-origin` /
     `COEP: require-corp` — verify the rebuilt `flowcaseweb/flowcase` image has
     the `routes/droplet.py` change (`docker compose up -d --build web`).
   - **videoCodec.** `ps -ef | grep Xvnc` inside the container must include
     `-videoCodec`. If absent, the startup wrapper is still stripping it.
   - **Stale nginx conf.** `docker exec flowcase-nginx nginx -t`. A
     `host not found in upstream` error means a dead session's conf is blocking
     reload; remove it (or restart web) and reload.

## Practical guidance

- Treat Flowcase proxy/auth issues as solved.
- Treat restart-related stale session/nginx issues as solved.
- The "background only" / black canvas / "stuck on Starting" issue is **solved**
  by: KasmVNC **1.3.4** in the image + COOP/COEP on the droplet page +
  not stripping `videoCodec` + `resize=scale`. See the RESOLVED section. Do not
  re-strip `videoCodec`/`allow_environment_variables` or re-add
  `compare_framebuffer: off` — those were 1.4.2 mitigations and break 1.3.4.
