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

## Resolved issue: Kasm "background only" / black canvas

### Root cause

The "background only" symptom was **not** a codec, paint, auth, or image-side
problem. It was a client-side resize-mode bug.

`static/js/droplet/main.js` connected every container session with
`resize=remote`. For a Kasm session that tells the noVNC client to resize the
**server framebuffer** to the iframe's pixel size. The Kasm desktop (XFCE root
window + panel) does not reflow on a KasmVNC dynamic resize, so the framebuffer
grew/shrank while the desktop content stayed in its original rectangle. The
visible canvas region ended up entirely outside the painted area → black
("background only"). This also fought the resolution pinned into
`~/.vnc/kasmvnc.yaml` by the startup wrapper.

### Fix

`main.js` now selects the resize mode per runtime:

```js
var resizeMode = isKasmRuntime ? 'scale' : 'remote';
```

`resize=scale` makes the KasmVNC client set `scaleViewport=true` and
`resizeSession=false`, so it **never** requests a remote resize. The server
framebuffer stays at the configured resolution (proven to fill the desktop
fully) and the canvas is scaled client-side to fit the iframe. Flowcase-native
images keep `remote` (worked as the control case).

### Evidence (verified end to end)

1. Server framebuffer at rest = configured `1280x720`, desktop fully painted,
   no black margins (captured via `ffmpeg -f x11grab` on `DISPLAY=:1`).
2. The old bug capture showed the desktop crammed into a small region of an
   oversized black framebuffer — the result of a `resize=remote` event.
3. KasmVNC client source (`www/assets/ui-*.js`) confirms the mapping:
   `rfb.scaleViewport = getSetting("resize")==="scale"`,
   `rfb.resizeSession = getSetting("resize")==="remote"`, and
   `_requestRemoteResize` is gated entirely on `resizeSession`.

### Verifying after redeploy

Static JS is baked into the prod web image, so prod needs a rebuild:
`docker compose up -d --build web`. The dev compose mounts the source, so the
change is already live there. Always test with a **freshly created** Kasm
session — old sessions never pick up startup/client changes.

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

5. **If a fresh session is still black**
   - Confirm `main.js` is sending `resize=scale` for the Kasm runtime (view
     source of `/static/js/droplet/main.js` through the browser, check cache
     bust). A stale cached `resize=remote` reproduces the original bug.
   - Confirm the server framebuffer matches the configured resolution and the
     desktop fills it (`ffmpeg -f x11grab` on `DISPLAY=:1`, or the step-3
     `xrandr` check). If the framebuffer is larger than the desktop content,
     something is still issuing a remote resize.
   - Image-side changes (different KasmVNC version, native rebuild) are **not**
     expected to be needed — the desktop renders fully at its native resolution.

## Practical guidance

- Treat Flowcase proxy/auth issues as solved.
- Treat restart-related stale session/nginx issues as solved.
- Treat the "background only" / black canvas issue as **solved** via
  `resize=scale` (see "Resolved issue"). Do not chase codec/paint/image-side
  causes for it; the previous "interactive client/rendering compatibility"
  framing was wrong.
