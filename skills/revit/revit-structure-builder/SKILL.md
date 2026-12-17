---
name: revit-structure-builder
description: Build the structural model in Revit. For a whole city mapped by revit-site-from-maps, every building gets native structural bearing walls, floor and roof slabs, storeys and slope-aware heights. For a single building, a short spec produces grids, levels, columns, beams, slabs, shear walls and pad footings. Use when the user asks for the structure, structural system, carcass, gros œuvre, ossature, murs porteurs, dalles, poteaux-poutres or skeleton, or continues the CityKit pipeline after the site step.
---

# Revit Structure Builder (CityKit · step 2 of 4)

**City mode.** This uses the project prepared by **revit-site-from-maps** (same `p`). Each building gets:
- **Native structural walls** on the wall centre-line, from below the ground to the roof (+ parapet). The type is `CK Bearing <cm> V<n>` with the colour-variant material, so the materials step can recolour the whole city in one pass.
- **Slabs.** LOD3 (hero) buildings get one per storey; LOD2 buildings get only the roof slab. The roof slab top is the terrace finish. LOD1 far context is already massed by the site step.
- **Slope-aware heights.** On hills the downhill façade gains storeys while the uphill side stays at street height, as in real hillside medinas.
- **Mass fallback.** Outlines that can't take walls get a coloured mass, so the city has no holes.
- **Real colours and stacked parts.** OSM `building:colour` becomes the wall material (`CK OSM #hex`), `roof:colour` the roof slab. OSM `building:part`s with `min_height` start at that height and are closed at their base, so towers, lanterns and roof tiers stack like the real building. Landmark parts share one ground level and get a single structural storey (the landmark kit dresses them).
- **Detail level.** Detail 1 builds coloured masses only (fast); 2 and up build native walls and slabs.

**Frame mode.** For one building from a spec: levels, named grids, columns, beams, slabs, shear walls and pad footings.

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

## City workflow

0. **Landmark part fixes (detail 5).** If a landmark spec has a `parts` section (written after studying the photos, see **revit-architecture-builder**), run `arch.landmark_parts` with `file='refs/landmarks/<id>.json'` now, before `struct.build`. It corrects OSM parts the photos contradict (rotation, size, heights, roof, colours).
1. **Optional re-plan, without touching Revit.** Use `struct.plan` when the user wants different storeys, roofs or density, or when research disagrees with the preset. Examples:
   - `overrides={'levels':{2:35,3:45,4:20},'roof':{'flat':65,'tile':35},'wall_t':0.5}`
   - `lod={'hero':150,'mid':400}`
   - `order='radial'`: the city grows from the focus outward, which is best for video. `'sweep'` builds west to east.
   - `max_hero` / `max_mid`: building counts when no radii are given.

   Tell the user the storeys histogram and roof mix in one line.
2. `struct.build`: repeat until `done`. Each call places ~130–220 buildings. The reply has `buildings`, `walls`, `slabs`, `progress` and `next`. Live mode commits every 2.5 s, so the screen recording shows the city rising.
3. Hand over to **revit-architecture-builder**.

**Native slabs.** The default slabs are Floor-category meshes, which are fast. `native_slabs=True` makes real Revit Floors wherever they clear the terrain. They are slow, about 1 s each, because Revit auto-joins them with walls and the Toposolid. Use it only for a few hero buildings or on request.

## Frame workflow (single building)

`struct.frame` with a spec in metres (`origin` in local x/y, or `ll=[lat,lon]` inside a project):
```python
spec={'name':'Riad A','ll':[35.1686,-5.2627],'rot':12,'grid':{'x':[0,4.5,9,13.5],'y':[0,5,10]},
      'levels':[0,3.2,6.4],'roof':9.6,'column':[0.3,0.3],'beam':[0.25,0.5],'slab':0.2,
      'walls':[{'a':[0,0],'b':[0,10],'t':0.2}],'footing':[1.4,0.6]}
result=ck.run(doc,'struct.frame',n='f3k1',p='chefchaouen',spec=spec)
```
It creates real Levels, Grids, Floors and Walls. Columns, beams and footings are DirectShapes in the Structural Columns, Framing and Foundation categories, so they need no loaded families.

## Ops

| op | key params | does |
|---|---|---|
| `struct.plan` | style, overrides, lod, focus, old_town, order, max_hero, max_mid | re-plan storeys, heights, roofs, LOD and colour variants |
| `struct.build` | budget, live, lods=(3,2), native_slabs, max_n | walls + slabs, resumable |
| `struct.frame` | spec | grid/frame structure for one building |
| `struct.redo` | ids | rebuild a few buildings' walls and slabs in place (e.g. landmark parts after a fix) |
| `clear` | layers=['struct'] | delete the structure (and the architecture that depends on it) to rebuild |
| `info` | what='near', near=[x,y] | building ids near a point |

## Notes

- **Tags.** Every element is tagged in **Comments** as `CK|struct.walls|<osm id>:<loop>:<edge>`. Schedules and filters can isolate it.
- **Speed.** About 5 calls per 1,000 buildings. Walls don't join each other: they are extended by half a thickness at both ends, which gives clean corners and is about 3× faster.
- **Walls missing after an Undo** in Revit: run `clear` with `layers=['struct']`, then `struct.build` again.
- **Rebuilding landmark parts** after `arch.landmark_parts`: `struct.redo` with `ids=['w1','w2']` rebuilds just those buildings' walls and slabs in place (it re-makes the shared slab batches that held them; ~10 s). Hosted openings go with the old walls, so for ordinary buildings re-run their arch; landmark parts are dressed by `arch.landmark_spec`.
