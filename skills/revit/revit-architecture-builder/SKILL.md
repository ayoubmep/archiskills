---
name: revit-architecture-builder
description: Add the architectural design to a Revit city or building made with CityKit. This covers doors, windows and arches (horseshoe, round, pointed) cut into the real walls, plus door leaves, frames, iron grilles, shutters, sills, entrance steps, painted plinths and flower pots. It also adds tile and green-tile roofs, domes, rooftop cabins and tanks, merlons, arches over alleys, and landmarks such as minarets (square or octagonal), kasbah towers, ramparts, city gates, fountains and arcades, all driven by regional style presets. It also models famous monuments as they really are, from reference photos (Wikimedia Commons, Mapillary, aerial) studied by Claude and turned into a landmark spec. Use when the user asks for facades, openings, doors, windows, roofs, ornament, details, landmarks, Moroccan or Andalusian details, or "l'architecture / les façades", or continues the CityKit pipeline after the structure step.
---

# Revit Architecture Builder (CityKit · step 3 of 4)

This skill works on the walls built by **revit-structure-builder**, in the same project `p`. The project's style preset decides the façade rhythm, opening shapes, roof mix and details.

**What it builds:**
- **Openings** are real `Opening` cuts in the native walls. Arches are a rectangular cut plus a spandrel infill in the wall material, so they read as true arches.
- **Doors** go on the façade nearest a street, at the actual ground height. Below the sill they get steps down to the street.
- **Windows** sit on each storey, keep clear of the ground and of neighbours' party walls, and keep a regional rhythm.
- **Hero buildings** (the nearest `dress_n`, 140 by default) get frames, grilles, shutters, sills, plinth bands, pots and lamps. Mid buildings get only cuts, door leaves and glass.
- **Roofs.** Tile roofs are native FootPrintRoofs where Revit allows, otherwise hip meshes. Flat terraces keep the parapet from the structure step, and some get rooftop cabins and tanks.
- **Alley arches and covered sabats** span narrow pedestrian alleys between facing houses.
- **3D-mapped landmarks** (OSM `building:part`s, e.g. Hassan II) never get a generic window grid: the **landmark kit** dresses them from a spec written after studying real photos (detail 5), and roofs follow OSM `roof:shape`/`roof:colour` (hip, gable, pyramid, dome, onion).
- **Detail gating.** Detail 1–2: roofs (+ landmarks at 2). Detail 3: openings, roofs, details, landmarks. Detail 4–5: also Art Deco bands, balconies with iron railings on street façades, wider hero dressing (`dress_n` 400/700), and the landmark kit for every landmark.
- **Landmarks** are generated automatically from OSM: a minaret at the corner of each mosque nearest a street, merlons and corner towers on forts, ramparts with towers along city walls, and gates at city-gate nodes.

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

1. `arch.build`: repeat until `done`. It skips the steps the project's detail level leaves out. It runs openings, then roofs, then details, then landmarks. Expect about 6–9 calls per 1,000 buildings, because openings are the slow part.
2. **Landmarks that matter for the video.**
   - Run `info` with `what='pois'` to list mosques, towers, gates and squares with their local x/y.
   - Check 1–2 facts per landmark: height, plan shape (square or octagonal) and colours. Then refine each one, for example:
     - `ck.run(doc,'arch.landmark',n='m1x2',kind='minaret',at={'poi':'Grande Mosquée'},shape='octagon',h=22,w=3.8,mat='wall7',accent='ochre')`
     - `kind='tower'` with `w`, `d`, `h`, `mat='earth'`
     - `kind='rampart'` with `pts=[[x,y],...]`, `h`, `t`, `towers_every`
     - `kind='gate'` with `ang`, `w`, `h`
     - `kind='dome'` with `r`, `base`
     - `kind='fountain'`
     - `kind='arcade'` with `pts`, `bay`, `h`
     - `kind='kasbah'` with `w`, `d`, `h`, `ang`
   - `at` accepts `[x,y]` in local metres, `{'ll':[lat,lon]}`, `{'b':'<building id>'}` or `{'poi':'name'}`. Before redoing an automatic landmark, remove it with `clear` and `layers=['arch.landmarks']`.
3. **Hero façade.** For the building in the main shot:
   - `info` with `what='near'` and `near=[x,y]` gives building ids.
   - `arch.facade` with `b='w123'`, `doors=[{'edge':2,'u':3.1,'w':1.2,'h':2.4,'arch':'horseshoe'}]` and `windows=[{'edge':2,'u':6,'z':4.1,'w':0.7,'h':0.9,'grille':True,'shutter':True}]`. `edge` is the outline edge index, `u` is metres along that edge, and `z` is metres above the ground floor.
4. **Reference photos and landmark specs (detail 5).** See the section below.
5. Hand over to **revit-materials-render**.

## Reference photos and landmark specs (detail 5)

The goal is to model each landmark as it really is, from evidence, not from a preset.
1. **Fetch** (done in the site step): `site_refs_start` writes `projects/<p>/refs/`. `refs.status` lists, per landmark cluster: Wikidata facts, photo count, contact sheets, the aerial **overlay**.
2. **Study, cheaply.** Read the contact sheets first (`refs/landmarks/<id>/sheet_NN.jpg`, 12 numbered thumbnails each), then open at most ~12 full photos: overall views, each façade, the tower top, a door, a detail of ornament. Read `overlay.jpg`: the OSM parts in red with their ids, numbered edges (cyan) and a 20 m grid in local x/y, on the aerial. Match photos to parts and edges there. Note what OSM gets wrong.
3. **Measure.** Use Wikidata heights, the OSM part heights (`arch.landmark_info cluster=<id>` gives every part with base/top above the landmark ground and edges `[i, length, facing azimuth, mid, street_m]`) and proportions read in the photos (e.g. a band is 1/15 of the tower height).
4. **Write the spec** to `refs/landmarks/<id>.json` (format below; `dev/examples/hassan2.landmark.json` in the CityKit repo is a full example). Put the reasoning in `notes` and the photos used in `photos`.
5. **Before struct.build**: `arch.landmark_parts` (part fixes). **After arch.build**: `arch.landmark_spec` with `file='refs/landmarks/<id>.json'`. It replaces its previous build, so iterate freely.
   - **Changing parts after the city is built:** run `arch.landmark_parts` with `spec={'parts': {...}}` holding **only the parts that change** (`scale` is applied to the current outline, so re-running the full section scales twice), then `struct.redo` with `ids=[...]` (rebuilds just those parts in place, seconds), then `arch.landmark_spec`. Keep the file's `parts` section at the final values for fresh runs.
   - **OSM part heights often include the roof** (a hall part tagged 28–50 m is a roof, not a box). Lower such parts to their wall top and draw the roof as a `roof` element; a truncated hip (`h`) gives the green-tile ring round a flat or higher centre.
   - **Doors are part of the study:** find the portal photos (connector `site_infra_refs_start` fetches `entrances_<building>` photos) and place `portal` elements: on facades by `edges` + `count`, and on the OSM entrances with `at='entrances'`. A facade with great portals usually has no portico in front: check before keeping an `arcade` on every edge.
6. **Compare.** Frame the landmark (`render.cameras only=['Landmark']`), and add a camera where a reference photo was taken: `render.cameras shots=[{'name':'Hall South','eye':[x,y,1.7],'at':[x,y,20],'fov':60}]` (heights above the terrain; check the line of sight is not blocked by another part). `render.look` it; compare with 2 photos from the same side. Fix the 2–3 biggest differences, rebuild, look again. Stop after 2 passes and tell the user what still differs.

**Spec format** (heights in metres above the landmark ground; `"top"`/`"base"` of a part also work):
```json
{"id": "hassan2", "cluster": "<lm id from refs.status>", "name": "...", "photos": [...], "notes": [...],
 "materials": {"marble": {"rgb": "#e2cfae", "tex": "marble"}, "stucco_carved": {"image": "refs/landmarks/x/crop.jpg", "scale": 4}},
 "parts": {"w123": {"align_to": "w456", "scale": 0.8, "top": 27, "base": 41, "roof": "flat", "wk": "marble", "rk": "tile_green_glazed"}},
 "elements": [{"type": "arcade", "part": "w456", "edges": [10, 13], "bay": 4.6, "h": 8.5, "depth": 5, "arch": "horseshoe"}, ...]}
```

| element | key params | for |
|---|---|---|
| `arcade` | part+edges or pts, bay, h, depth, pier, arch, arch_h, mat, spandrel, dado{h,mat}, band{h,mat}, columns, roof_tile{pitch,mat} | porticoes, galleries, esplanade wings |
| `portal` | part + edge/u, us, edges+count, or at='entrances'; w, h, arch, frame, proj, fan{r, rays, mat, mat2}, side{w, h, gap}, studs, border_mat, door_mat, col_mat | monumental doors: carved field in an alfiz, radiating voussoir fan, zellige rings, studded bronze leaf, side doors, columns; `at='entrances'` puts one on every OSM entrance of the part / cluster |
| `blind_arches` | part+edges, z, w, h, spacing, arch, mat, frame_mat, frame, frame_shape (rect, arch), between, proj | windows, niches, big carved arches (nest with larger `proj`); `frame_shape:'arch'` = carved band following the arch (fans, rosettes); `between:true` = niches between a row with the same spacing |
| `panels` | part+edges, from, to, margin, pattern (sebka, darj_ktaf, grid, arches), rows, cols, strip, bg_mat, mat | minaret/tower faces |
| `band` | part+edges, z, h, proj, mat | zellige friezes, carved stucco, green-tile courses |
| `cornice` | part+edges, z, h, proj, mat, brackets | cedar eaves with corbels, stone cornices |
| `roof` | part, kind (hip, gable, pyramid, tent, flat), pitch, overhang, z, mat, eave{h,mat}, h + top_mat (hip cut flat at rise h) | glazed-tile roofs; truncated hips for hall roof rings |
| `merlons` | part+edges, z, w, gap, h, depth, mat | stepped crenellations |
| `jamour` | part (top) or at, spheres [r...], rod, mat | minaret finial |
| `colonnade`, `fountain`, `box`, `cylinder`, `dome`, `prism`, `pyramid` | at/pts/ring, sizes, mat | anything else |

Materials: palette slots plus `marble`, `stucco_carved`, `zellige_green`, `zellige_blue`, `tile_green_glazed`, `cedar`, `gold`, `brass`. `tex` keys include `marble`, `mosaic`, `tile_sq`, `hardwood`; `image` uses a photo crop as texture (`scale` = its real width in m). Revit maps textures on these mesh shapes without UVs, so a photo on a vertical ornament face can streak: use photo crops for repetitive, fine patterns (lattice, carved stucco), and tinted textures (`mosaic`, `tile_sq`) for zellige and glazed tile. Credit photo sources from `refs/manifest.json` when the user publishes.

## Ops

| op | key params | does |
|---|---|---|
| `arch.build` | budget, live, steps | openings, roofs, details, landmarks (resumable) |
| `arch.openings` / `arch.roofs` / `arch.details` / `arch.landmarks` | lods=(3,2) | one stage |
| `arch.landmark` | kind, at, h, w, d, shape, mat, accent, ang, pts | one landmark |
| `arch.facade` | b, doors, windows | hand-designed openings on one building |
| `arch.landmark_info` | cluster or near=[x,y] | landmark parts, heights, numbered edges |
| `arch.landmark_parts` | file or spec | fix OSM parts before struct.build (align, scale, heights, roof, colours) |
| `struct.redo` | ids | rebuild a few parts' walls and slabs in place after a parts fix |
| `arch.landmark_spec` | file or spec | build / rebuild a landmark from its spec |
| `clear` | layers=['arch.openings' / 'arch.roofs' / 'arch.details' / 'arch.landmarks' / 'arch.landmark.<id>'] | remove a stage to redo it (clearing `arch` or `arch.openings` also removes the wall cuts) |

## Style knobs

Patch these through `project` with `style_overrides`, then rerun the stage:
- `win`: `w`, `h`, `sill`, `spacing`, `gf` (chance of ground-floor windows), `keep`, `grille`, `shutter`, `arch`, `frame`
- `door`: `w`, `h`, `arch`, `frame`, `steps`
- `det`: probabilities for `pots`, `plinth`, `cabin`, `tank`, `alley_arch`, `lamps`, `dish`, `merlons`
- `tile_slope`, `overhang`, `dress_n`
- `mosque`: `minaret` (`square` or `octagon`), `roof`, `minaret_h`, `minaret_w`

Each preset also has `_new` variants of these keys, used outside the old town.

## Notes

- **Speed.** Openings dominate: about 4–9 openings per second including commits. Lower `dress_n` or `win.keep` for big cities.
- **Mesh roofs.** If the reply says `native roofs unavailable`, roofs were meshed (this happens in background documents). They look the same in renders.
- **Categories.** Details are DirectShapes in the Doors, Windows and Generic Models categories, named `CK …`, so visibility and graphics can filter them.
