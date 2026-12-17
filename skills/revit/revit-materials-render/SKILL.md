---
name: revit-materials-render
description: Finish a Revit model as visuals. One call recolours every CityKit material with a regional palette (lime-wash blues, ochre pisé, terracotta, cobbles, foliage) using tinted Autodesk textures, with an animated reveal for reels. It sets the real sun for the site (golden hour, sunset or any time), auto-composes cameras (9:16 reel, 16:9 film, drone, eye-level alley, landmark), exports PNG stills and orbit or fly-through frame sequences for MP4, prepares Revit renderer settings, and exports FBX for Twinmotion, D5, Lumion or Blender. Use for materials, colours, textures, "matériaux", render, "rendu", images, camera, golden hour, video, reel, drone shot or animation in Revit.
---

# Revit Materials & Render (CityKit · step 4 of 4)

**How materials work.** Every CityKit element points at a slot material named `CK …`: walls V1–V8, plinth, trim, roofs, doors, frames, iron, glass, ground, grass, street, steps, water, foliage, pots and so on. A palette rewrites all slots in one pass, so the massing model turns into the finished city instantly. Each slot gets:
- a shading colour, and
- a render appearance: a Generic asset with an Autodesk library bitmap (stucco, cobble, roof tiles, grass, rock, wood…) tinted to the palette colour.

**Real colours.** OSM colours and aerial roof colours have their own slots (`CK OSM #hex` walls, `CK OSM Roof #hex` tiled roofs, `CK OSM Terrace #hex` flat terraces). `mat.palette` gives them a tinted texture automatically and never repaints them with the palette. Landmark materials come from the landmark spec. Slots created after a palette was applied get their appearance at once.

**Cameras** are aimed from the site data: the sun direction, the uphill backdrop, the alleys with the most steps, and the main mosque or square.

## Running CityKit in Revit (same protocol in all 4 CityKit skills)

CityKit is the Revit-side Python library these skills drive (`%USERPROFILE%\CityKit\citykit`). Never re-implement it and never paste its code: every step is ONE short exec call through the user's Revit connector.

**Call template**. Only `OP` and the keyword arguments change:
```python
import sys,os;R=os.path.join(os.path.expanduser('~'),'CityKit');R in sys.path or sys.path.insert(0,R)
import citykit as ck;ck=ck.fresh();result=ck.run(doc,'OP',n='k7q2',p='PROJECT',...)
```
- **Connector settings.**
  - OmniBridge `cad_modify` (app `revit`): the connector wraps each script in its own transaction, which CityKit detects. `newdoc`, switching views and image export may refuse there: ask the user to do those steps by hand.
  - BIMBridge `revit_exec`: use `mode="raw"`. CityKit opens its own transactions, groups undo and silences warnings, so `dry_run` does not apply.
  - BIMLink / bimbridge_easy `revit_execute`: use `dry_run=false` and a fresh `request_id`. The connector keeps its own transaction open, so `newdoc`, switching views and image export may refuse. Ask the user to do those steps by hand.
  - pyRevit / RevitPythonShell: add `doc=__revit__.ActiveUIDocument.Document` first.
- **Replies are small JSON objects** with `ok`, `error`, `done`, `progress` and `next`. If `done` is false, send the same call again (progress is saved on disk) until it is true. Keep `budget` at 35 s or less, because connectors time out at about 60 s.
- **Nonce.** Set `n` to 4 random characters. The reply echoes it. A reply with a different `n` is a late answer to an earlier call: ignore it and call `status`.
- **After a timeout**, don't resend straight away. Wait about 30 s, call `status`, then continue from `next`.
- **Help.** `ck.run(doc,'help',name='OP')` returns an op's parameters and docstring. Only open the library source when debugging.
- **Token rules.**
  - Summarise each reply for the user in one line. Never paste raw JSON.
  - Do at most 3 web searches per city, and only for facts the user didn't give.
  - Don't run any image QA of your own. `render.look` is the only exception, and only when you can view the image.

**Install (once per PC).** If `import citykit` fails, the library is missing. Pick the first route that works:
1. **Claude Desktop with access to the user's folders.** Ask for access to `~/CityKit`, then copy this skill's `scripts/citykit/*.py` into `~/CityKit/citykit/`.
2. **Claude Code on the same PC.** Copy `scripts/citykit` to `%USERPROFILE%\CityKit\citykit`.
3. **Anything else.** Ask the user to unzip `CityKit.zip` so that `C:\Users\<name>\CityKit\citykit\__init__.py` exists.

Check the install with `ck.run(doc,'status',scan=False)`.

**Safety.** CityKit only builds in a dedicated project. It refuses workshared or cloud models. Never pass `force=True` on someone's production model. Use `newdoc` instead.

## Workflow

1. **Palette.** For the reel's reveal moment, run `ck.run(doc,'mat.palette',n='p0k3',p='chefchaouen',name='chefchaouen',animate=True,delay=0.4)`. Wall variants change one by one while the view refreshes. Without `animate` it is a single pass of about 20–30 s.
1b. **Ground (detail 4+).** If `refs/ground.json` exists (the connector's aerial step), run `mat.ground`: the whole site gets its real ground colours. `mat.palette` leaves it alone (the photo slot is outside the palettes). Large photos display a little soft up close; aerial and street views read well.
2. **Tweaks**, only if the user asks:
   - `mat.set` with `slot='wall3'`, `rgb='#3F8FD8'`, `tex='stucco'` and `gloss=0.1`.
   - `mat.variants` with `weights={'1':20,'2':20,'7':30}` re-rolls which houses get which colour.
   - `mat.list` lists palettes, slots and styles.
   - `mat.set` with `image='C:/.../refs/landmarks/<id>/crop.jpg'` and `scale=<metres>` uses a photo crop as the texture (credit the source from `refs/manifest.json`).
3. **Sun.** Run `render.sun` with `when='golden'` and a date such as `'2026-10-20'`. Other values for `when`: `golden_am`, `sunset`, `blue`, `morning`, `afternoon`, `noon`, or `hour='17:40'` in local time. It uses the project's lat/lon and `tz`, sets a matching sky gradient and returns the sun's altitude and azimuth.
4. **Cameras.** Run `render.cameras` with `preset='reel'` (9:16), `'film'` (16:9) or `'square'`, until `done`. It creates `CK Cam Aerial`, `Low Aerial`, `Drone`, `Alley 1-3` and `Landmark` (the tallest landmark cluster, framed whole from a point on land; else the main mosque). Rebuild a single shot with `only=['Drone']`, or all of them with `redo=True`.
5. **One manual step.** The Revit API cannot switch shadows on. Ask the user once to turn **Shadows** on in the **CK City** view (view control bar, or Graphic Display Options for Ambient Shadows too), then run `render.shadows` (default `src='CK City'`): it copies that setting to every CK Cam view through a "CK Shadows" template that controls only shadows, so sky and sun stay. Re-run it after adding cameras. Verify on one export before exporting the rest: without shadows, arcades and recesses read flat.
6. **Stills.** Run `render.export` with `w=1080` and `h=1920`, repeating with `views=left` if needed. PNGs go to `~/CityKit/projects/<p>/renders/`. If you can view images (for example through device file staging), check one with `render.look`.
7. **Video.**
   - Run `render.orbit` with `frames=96` and `sweep=120`, or with `path=[[x,y,z],...]` for a fly-through, until `done`. Frames go to `frames/<name>/f_0001.png…`.
   - Make the MP4 with `ffmpeg -framerate 24 -i f_%04d.png -c:v libx264 -pix_fmt yuv420p -crf 18 out.mp4` if a shell is available. Otherwise the user imports the sequence into CapCut or Premiere.
8. **Photoreal options.**
   - `render.settings` with `quality='high'` (or `'best'`) prepares Revit's renderer on the CK cameras. The user then presses Render, or Render in Cloud.
   - `render.fbx` with `view='CK City'` exports to Twinmotion, D5, Lumion or Blender, materials included.

## Ops

| op | key params | does |
|---|---|---|
| `mat.palette` | name, overrides={'wall1':'#2F63B5'}, textures, animate, delay | apply a palette to all slots |
| `mat.set` | slot, rgb, tex, gloss, tr, scale | change one slot |
| `mat.variants` | weights | re-roll building colour variants and retype the walls |
| `mat.list` | | palettes, styles, slots, texture keys |
| `render.sun` | when, date, hour, views, sky | real sun and sky on CK views |
| `render.cameras` | preset, aspect, only, redo, style, shots | auto-composed cameras; `shots=[{name, eye:[x,y,h], at:[x,y,h], fov}]` adds hand-placed ones (h above terrain), e.g. matching a reference photo |
| `render.shadows` | src, views | copy the Shadows setting of one view (default CK City) to the CK Cam views |
| `mat.ground` | on, keep, dx, dy, deck | drape the aerial (`refs/ground.jpg`) on the Toposolid and its sub-divisions as a georeferenced photo: real paving, lawns, sand instead of grey ground; platform decks get `deck` (marble) |
| `render.export` | views, w, h, folder | PNG stills (resumable via `left`) |
| `render.look` | view | quick QA image of the active or named view |
| `render.orbit` | frames, sweep, elev, radius, target, path, w, h, name | frame sequence (resumable) |
| `render.settings` | views, quality, background, exposure | Revit renderer setup |
| `render.fbx` | view | FBX export |
| `render.open` | name | make a view active (raw mode) |

## Palettes

| palette | look |
|---|---|
| `chefchaouen` | 6 blues + white, plinths, red tiles, blue cobbles and steps |
| `ksar` | red and ochre earth |
| `medina` | pink and ochre plaster, green tiles |
| `whitewashed` | white with blue doors and domes |
| `casablanca` | white and cream renders, light terraces, green shutters, iron balconies |
| `european` | warm renders, terracotta |
| `modern` | neutral greys |
| `massing` | white study model |

**Texture keys** for `tex`: `stucco`, `stucco_coarse`, `stucco_trowel`, `tile_red`, `cobble`, `riverstone`, `pavers_tc`, `asphalt`, `grass`, `gravel`, `soil`, `rock`, `fieldstone`, `rubble`, `wood`, `oak`, `terracotta`, `mulch`, `sand`. Neutral textures are tinted by the slot colour.

## Notes

- **Reel tip.** A strong 19 s sequence is site, then structure rising, then façades, then `mat.palette animate=True` (the city turns blue), then a golden-hour orbit.
- **Export time.** Each image takes about 10–25 s in a big model. Exports render the view's own visual style, so Realistic gives textures.
- **Camera framing.** Cameras use a 9:16 crop and frame on the long side. If a framing is off, pass explicit positions with `render.orbit` `path`, or edit the camera in Revit.
