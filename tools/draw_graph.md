# Editing the road graph visually

**Right-click and drag-to-connect (live viewer, Edit site).** Right-click a point on a road to turn it into a
ramp, crusher, dump, workshop, pit face, junction or gate point; the road is split there into two roads.
Right-click a node to change its type, turn it back into a plain road point (the two roads at it merge
into one; a node with one or three-plus roads must be disconnected or kept), disconnect one of its roads (the road gets its own end node, nudged
aside so you can grab it) or delete it. Right-click an empty spot to place a component. To connect roads,
drag a node and release it on top of another node: nothing happens while passing over, only on release.
One of the two must be a plain junction (a component keeps its identity), and towers cannot be joined.
Duplicate or looping roads created by a join are removed.

**Undo/redo.** Ctrl/Cmd+Z undoes the last edit in Edit site (Ctrl/Cmd+Shift+Z or Ctrl+Y redoes), or use the Undo and
Redo buttons. A drag, a menu action or a property change is one step; up to 100 steps are kept while the page
is open. Revert clears the history. Typing in a field keeps the browser's own text undo.

**In the live viewer (easiest).** Run `python -m haulsim live config/scenario_baseline.yaml`, open the
printed URL, choose Satellite or Street, press **Edit roads**, then drag nodes and white vertices,
double-click a road to add a vertex, Shift-click a vertex to delete it. **Save & restart** validates
the graph, recomputes every `length_m` from the drawn geometry, rewrites `config/site.geojson`
and restarts the simulation. An invalid graph is rejected and nothing is written. Revert discards
unsaved edits. The same editor adds and deletes nodes and roads and edits their properties; see the README
for starting a new site anywhere. The server must be restarted after editing the file by hand.

**With geojson.io or by hand.**

`config/site.geojson` is a plain GeoJSON FeatureCollection, so any GeoJSON editor works.

1. Open <https://geojson.io> and drag `config/site.geojson` onto the map (or paste it into the JSON pane).
   The basemap is a third-party service with its own terms; no imagery is stored in this repo.
2. Move points and vertices with the select tool. To add a **node**, draw a marker and set
   properties `id`, `type` (`pit_face|junction|ramp|crusher|dump|workshop|gate_point|tower`);
   `pit_face` nodes also take `material` (`ore|waste`), towers may take `range_m`.
3. To add an **edge**, draw a line from one node to another and set `id`, `from`, `to`,
   `length_m`, `speed_limit_kmh`, and optionally `grade_pct`, `one_way`, `gate_id`, `single_lane`.
   Keep the first and last vertices on the end nodes. `length_m` should be within 15% of the drawn
   line (the validator warns otherwise).
4. Save as `config/site.geojson` and re-validate:

   ```bash
   python -m haulsim validate-graph config/site.geojson
   ```

   It reports duplicate IDs, dangling edges, nodes that cannot reach (or be reached from) the
   workshop, parallel edges, missing node roles and length mismatches. Exit code 1 on errors.

Polygons in the file (`kind`: `pit_outline`, `salt_lake`, `plant_area`) are map context only and are
ignored by the loader. `tools/make_site.py` regenerates the whole file from metre offsets if you
prefer editing numbers to dragging points.

## Tracing over satellite imagery

Run the live viewer (`python -m haulsim live config/scenario_baseline.yaml`), choose **Satellite**,
and open `viewer/index.html?bare=1&box=xmin,ymin,xmax,ymax` (metres east/north of the site centre).
`bare=1` hides the graph and draws a labelled 100 m grid so you can read coordinates straight off
the imagery; `box` zooms to a region (about 800 x 500 m fills the view). Put the readings into
`NODES`/`EDGES` in `tools/make_site.py` and re-run it. Only your own coordinates are stored, never imagery.
