---
name: revit-site-from-maps
description: Model any real place in Revit from live map data. Real elevation becomes a native Toposolid; OpenStreetMap adds streets and stepped alleys, rivers, parks, plazas, trees and surrounding city massing, all at true coordinates. Use for any request to model a city, town, village, medina, neighbourhood, site, terrain, topography or urban context in Revit, including "from Google Maps/OpenStreetMap", "modélise le site / le terrain / la ville". Also use it when the user wants to choose the site on a map ("pick on the map", "choisir sur la carte", "let me choose the place"), and to start the CityKit pipeline (site, then structure, architecture, materials and render).
---

# Revit Site from Maps (CityKit · step 1 of 4)

This skill turns a place name or coordinates into a Revit site model.

**What it builds:**
- A native **Toposolid**. Revit 2022 and 2023 get a TopographySurface instead.
- **Landcover sub-divisions** for parks, forest, farmland, plazas and lakes.
- **Draped streets.** Steep pedestrian alleys become real **stairs**.
- **Rivers**, flowing downhill.
- **The sea**, cut along the OSM coastline: water only on the sea side, never in inland low spots.
- **Infrastructure** from OSM: road **tunnels** (the Toposolid is excavated along the approach ramps, with trench walls, portal headwalls and dark mouths; light wells open in the roundabout islands above), **sea walls**, retaining and terrace walls, breakwaters, roundabout island walls.
- **Trees** from OSM, planting scattered by land use and, at detail 4+, the tree canopies and planting read from the aerial photo.
- **Real ground colours** (detail 4+): the aerial photo draped on the Toposolid (`mat.ground`): paving, lawns, sand, plaza patterns instead of flat grey ground.
- **Far context massing.**
- Every building's storeys, roof type and colour variant, planned now for the next skills. OSM 3D tags are honoured: `height`, `min_height` (stacked parts), `roof:shape`, `roof:colour`, `building:colour`. Monuments (mosques, churches, towers, forts, named or Wikidata buildings and their OSM parts) are grouped into **landmark clusters**.

**Data sources:**
- OpenStreetMap: © OpenStreetMap contributors, ODbL. It is fetched through the OSM API, with Overpass mirrors as fallback.
- Elevation: AWS Terrain Tiles / Mapzen terrarium, ~5–30 m.
- Reference material (detail 4–5, through the CityKit Connector): Wikidata, Wikimedia Commons, Mapillary, Esri World Imagery. Credits are in `refs/ATTRIBUTION.txt`.

Everything is fetched from the user's PC through Revit. No API keys are needed.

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

1. **Check.** Run `status` with `scan=False`. If it errors, install (see above).
2. **Pick on the map.** Do this when the user asks to choose on a map, or gives a town or district but no exact point, and the CityKit Connector's `site_pick` tool is available (load it if it is deferred).
   - Call `site_pick` and pre-fill it with whatever the user already said: `place`, `radius`, `style`, `name`, `detail`.
   - If you have a built-in browser pane, pass `open_browser=false` and open the returned `url` there. Otherwise leave the default, which opens the user's own browser. If neither works, give the user the `url`.
   - Tell the user in one line: "The map is open: search an address or click the spot, set the radius and the detail level, then press **Model this site**."
   - Call `site_pick_result(pick_id)` until `done` is true. Each call waits up to 50 s, so keep calling quietly. After about 10 minutes with no pick, ask the user whether to keep waiting.
   - The reply gives `name`, `place`, `lat`, `lon`, `radius`, `old_town`, `style`, `landscape`, `detail` (1–5) and `buildings_estimate`. Pass `detail` to `project`. The picked point is final: never move it to a geocoded centre. Use `name` as `p`. When `style` or `old_town` is null, choose it yourself as in Brief.
   - If `buildings_estimate` is above 2,500, say so and either set `lod` or ask whether to reduce the radius. The user saw that warning on the map and may have accepted it.
   - A pick also means the user wants the **full run** (see below), unless they said otherwise.
   - Without the connector, go straight to Brief.
3. **Brief.** Settle these values from the request, or take them from the map pick. Look up only what is missing (≤3 searches), then state the choices in one line.
   - `place`: the name.
   - `lat`/`lon`: the landmark or main square the video should centre on. Do not use the administrative centroid; geocoders often return it and it can be off by hundreds of metres.
   - `radius`, in metres: 250–400 for a dense historic core, 600 for a town centre, 800–1000 for a district. Stay at or under about 2,500 buildings.
   - `style`: leave it out and `project` suggests one from the place and location (`style_why` in the reply). Override only with a reason, and state it. **Climate rule:** never `european` (steep tile roofs) for Morocco or any hot, dry city; Moroccan city centres are `casablanca`, old medinas `medina`/`chefchaouen`, earthen towns `ksar`.
   - `detail`: from the pick, else 3. See Detail levels below.
   - `tz`: the UTC offset, needed for a correct sun later. Morocco is 1.
   - `old_town`: radius in metres of the historic core. Buildings outside it get the "new town" rules.
   - `landscape`: km of surrounding mountains as a coarse mesh ring. 0 means off. Use 2–4 when the backdrop matters.
4. `project`: `ck.run(doc,'project',p='chefchaouen',place='Chefchaouen, Morocco',lat=35.1684,lon=-5.2623,radius=600,tz=1,old_town=450,detail=3)`
5. `newdoc` (raw mode, pass `uiapp=uiapp`). It creates `<p>.rvt` from the default template, saves it in the project folder and opens it. If the connector can't, ask the user to create and open a new project, then continue.
6. `site.fetch`: repeat until `done`. If OSM servers are busy it rotates automatically. To force a source, use `source='osmapi'` or `'overpass'`.
7. `site.prepare`: no Revit change. Tell the user the building, street and tree counts, the relief range, the coast (`coast.source`: `osm coastline`, `dem bathymetry` or `none`), the landmark clusters, the infrastructure found (`infra`: tunnels, light wells, sea / retaining walls, entrances) and the LOD split. If buildings exceed ~2,500, rerun with a smaller radius or `lod`.
8. **References (detail ≥ 4).** Needs the CityKit Connector (`site_refs_start`, `job_status`).
   - Start `site_refs_start(name=p, sources=[...])`: detail 4 → `["aerial"]`; detail 5 → all sources (add `names=["<landmark name>"]` when OSM has no name for the main monument).
   - Poll `job_status` quietly until done, then report one line: Wikidata entity, photos per landmark, aerial roofs. Mapillary needs a token in the connector settings; if it is missing, say so once and go on.
   - `refs.apply`: aerial terrace colours into the plan (roof *types* stay with OSM and the style). The aerial step also writes `refs/ground.jpg` (the photo cropped to the terrain) and `refs/vegetation.json` (canopies and planting): `site.trees` plants them and `mat.ground` drapes the photo (materials step).
   - Detail 5, infrastructure: `site_infra_refs_start(name=p)` (see **Infrastructure** below).
   - Detail 5: the landmark study happens now (see **revit-architecture-builder**, Reference photos): write the spec and run `arch.landmark_parts` **before** `struct.build`, so photo-corrected parts are built right.
9. `site.view`: opens the **CK City** 3D view framed on the site. This is the live view to screen-record.
10. `site.build`: repeat until `done`. Layers run in this order: location (lat/lon/time zone), terrain, landcover, water (rivers + sea), streets and stairs, infra (tunnels, walls, roundabouts), trees, context. Each tunnel excavation takes 15–60 s, so `site.build` may need extra calls on sites with tunnels.
11. Hand over to **revit-structure-builder**. The same project `p` carries on.

## Infrastructure: tunnels, sea walls, walls (photo study)

`site.prepare` groups OSM infrastructure into `site.json["infra"]`; `site.infra_info` lists it with ids:
- **tunnels**: road ways tagged `tunnel=yes`, twin tubes joined, each **portal** with its width, road level (7 m below ground) and the **approach ramps** traced through the connecting streets (116 m at 6 %). `site.streets` lowers those ramps; `site.infra` excavates the Toposolid under them (sloped floors + `ExcavateBy`), builds the trench walls, parapets, the portal headwall with dark mouths and the covered tubes.
- **roundabouts** over a tunnel get a **light well** (elliptic opening down to the tunnel road) and every roundabout a low island wall.
- **walls**: `barrier=retaining_wall|wall`, `man_made=breakwater|pier|...`, classed `seawall` when one side is sea; heights from the terrain (top on the high side, foot on the low side / sea floor).
- **entrances**: OSM entrance nodes on their building edge (`portal` elements use them, see architecture).

Photo study (detail 5), same loop as landmarks:
1. `site_infra_refs_start(name=p)` (connector) → `refs/infra/<feature id>/` photos, `sheet_NN.jpg`, `overlay.jpg` (the feature on the aerial with numbered vertices and a metre grid), `features.json`. Commons rarely has tunnels: Mapillary (token) is the source for portals and trenches; otherwise design from the aerial and the local street furniture in the photos.
2. Read the overlays and sheets, open the useful photos, then write `refs/infra/<name>.json`:
```json
{"id": "site_infra", "photos": [...], "notes": [...],
 "defaults": {"retaining_wall": {"mat": "stone", "coping_mat": "marble"}, "island": {"h": 0.9}},
 "features": {
  "seawall_w123": {"style": "arcaded", "mat": "seawall", "bay": 3.0, "niche_h": 1.9, "stain": 1.3,
                   "riprap": "ends", "platform": {"z": -2.4, "band": 42, "s": [55, 550], "sea_band": 9}},
  "seawall_w456": {"style": "wave_return", "mat": "concrete", "parapet": 0.9, "riprap": "all"},
  "tunnel_w789": {"portal_mat": "paint_white", "parapet": 1.1, "depth": 7.0, "clear": 5.0},
  "roundabout_w321": {"a": 20, "b": 8, "parapet": 1.0}, "wall_w654": {"skip": true}}}
```
   - wall `style`: `plain` (body + coping), `arcaded` (pilasters every `bay` + pointed niches, e.g. a mosque platform), `wave_return` (curved lip, corniche), `mound` (breakwater rocks), `deck` (pier); `riprap`: `ends`, `all` or `[[s0, s1], ...]` metres along the wall; `top` / `raise` fix the crown.
   - `platform` on a sea wall: a flat quay / esplanade at `z` (local m) over `band` m inland (excavates terrain bumps; coarse DEMs include big buildings) and `sea_band` m of sea bed dug in front of the wall.
3. `site.infra` with `redo=True` rebuilds the meshes from the spec (excavations stay); after changing a tunnel's depth or a platform, `site.infra_recut` with `prefix=<feature id>` first, then `site.infra`.
4. Add a camera where a photo was taken (`render.cameras shots=[...]`), export and compare.

Revit behaviours to know: each excavation recomputes the whole Toposolid (15–60 s, one per call); excavating the host does not cut landcover sub-divisions (`site.infra` cuts them too; `site.infra_fixsub` for older projects); two excavations that only touch leave a zero-thickness earth sheet between them, so each ramp is one sloped piece.

## Full run (site → structure → architecture)

Use this after a map pick, or when the user asks for everything in one go ("model the whole thing", "lance tout"). Run the steps back to back, without stopping between skills:
1. This skill, steps 3–10 (step 8 only at detail ≥ 4).
2. **revit-structure-builder**, city workflow. Skip the optional re-plan unless the brief calls for it.
3. **revit-architecture-builder**, workflow steps 1–2. At detail 5, build each landmark spec with `arch.landmark_spec` and compare it with the photos (at most 2 refinement passes per landmark).

Rules for a full run:
- Give one line per finished stage: site (buildings, streets, relief), structure (storeys mix), architecture (openings, roofs, landmarks).
- Stop and ask only on an error you can't recover from, a `newdoc` the connector refuses, or a choice the pick left open that changes the result a lot.
- At the end, offer **revit-materials-render** as the next step. Don't start it unasked: it changes the look and takes time.

## Ops

| op | key params | does |
|---|---|---|
| `project` | p, place, lat, lon, radius, style (None = suggest), tz, old_town, focus, lod, landscape, style_overrides, detail | create or update the project (geocodes `place` if no lat/lon) |
| `newdoc` | uiapp, template | new `.rvt` for the project, opened (raw mode) |
| `site.fetch` | source, refresh | terrain tiles + OSM, cached and resumable |
| `site.prepare` | cell | DEM → local grid, OSM → features, plan every building |
| `site.build` | layers, budget, live | all layers, resumable |
| `site.terrain` / `site.landcover` / `site.water` / `site.streets` / `site.trees` / `site.context` | each layer alone | |
| `site.infra` | steps (cuts, tunnels, walls, roundabouts), spec, file, redo | tunnels + excavations, walls, roundabouts (resumable) |
| `site.infra_info` | kind | infrastructure ids for specs |
| `site.infra_recut` | prefix | undo excavations (feature id / key prefix) to redo them |
| `site.infra_fixsub` | | let old excavations cut landcover sub-divisions too |
| `site.view` | style (`realistic`, `shaded`) | overview camera, made active |
| `info` | what (`pois`, `squares`, `stats`, `near`), near=[x,y] | landmarks with local x/y in metres, for cameras and landmarks |
| `refs.apply` / `refs.status` | min_px | aerial roof colours into the plan / what references exist |
| `status` / `clear` | layers=['site.streets'] | inspect, or delete and rebuild a layer |

**Local coordinates.** x points east and y points north, in metres from the project centre. z is metres relative to `zref`, the terrain height at the centre. `info` returns positions in this frame.

**Knobs.**
- `lod={'hero':180,'mid':450}` sets the radii for full detail and for walls with openings. By default the 260 and 950 nearest buildings get each level.
- `style_overrides` patches any preset key, for example `{'levels':{2:30,3:45,4:25},'roof':{'flat':70,'tile':30}}`.
- `focus=[lat,lon]` sets where detail and cameras concentrate.

## Detail levels

| level | name | builds | refs |
|---|---|---|---|
| 1 | Massing | terrain, sea, streets, coloured masses | – |
| 2 | Shell | native walls, slabs, roofs with OSM colours and stacked parts; tunnels and walls | – |
| 3 | Façades | doors, windows, glass, plinths, rooftop life, roundabout islands (default) | – |
| 4 | Dressed | + balconies, Art Deco bands, aerial roof colours, landmark kit, aerial ground photo and planting | aerial |
| 5 | Reality | + Claude studies photos: landmark specs, infrastructure specs, portals, photo textures | all + infra |

## Styles

| style | for |
|---|---|
| `casablanca` | Moroccan city centres (Casablanca, Rabat ville, Tangier, Agadir): white and cream Art Deco / Neo-Mauresque blocks, 4–8 storeys, flat terraces, iron balconies |
| `chefchaouen` | blue Rif medina: lime-wash blues, flat terraces + red tiles, stepped alleys, flower pots, octagonal minaret |
| `ksar` | earthen ksour and kasbahs (Aït Ben Haddou, Draa, Todra): pisé, merlons, towers, palms |
| `medina` | Fes, Marrakech, Rabat: ochre and pink plaster, riads, green-tiled mosques, square minarets |
| `whitewashed` | Cyclades, Andalusia, Sidi Bou Said: white cubes, blue doors, domes |
| `european` | temperate European old towns with pitched tile roofs and 3–5 storeys (never for hot, dry climates) |
| `modern` | contemporary RC blocks, 4–10 storeys |

## Notes

- **Speed.** The fetch takes ~15 s and prepare 5–30 s. The site build takes 1–3 calls for ~1,000 buildings. Live mode refreshes the view every 2.5 s, so recordings show the city appearing.
- **Thin OSM coverage.** If there are fewer than 30 buildings, tell the user the area is poorly mapped. Offer a larger radius or a nearby better-mapped district.
- **Bad outlines.** Self-intersecting or spiky OSM outlines are repaired automatically: cleaned, simplified, hull or rectangle. The prepare `notes` count the repairs.
- **Coast.** The sea comes from the OSM coastline (sea on the right of the way). Without one, only DEM cells more than 10 m below sea level are sea. Land next to a mapped coast never dips below sea level.
- **Roofs.** Pitched roofs come from OSM (`roof:shape`, `roof:material`) or from the style; hot/dry presets never add random pitched roofs. The aerial gives colours only.
- **Data files** live in `~/CityKit/projects/<p>/`: `osm_*.json`, `terrain.json` (with the `sea` mask), `site.json`, `plan.json`, `state.json`, `refs/`. A rebuild reuses them without downloading again.
