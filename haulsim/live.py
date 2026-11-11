"""Live mode: run the simulation paced in a thread and serve the viewer plus a small JSON API.

GET  /api/site            the current road graph (GeoJSON)
POST /api/settings        change fleet size (JSON: trucks); restarts the simulation
GET  /api/info            fault types and the targets that accept them
GET  /api/events?since=N  events from index N onwards
POST /api/fault           inject one fault now (JSON: type, target, duration, value_ms, value_pct)
POST /api/pause           pause or resume the simulation (JSON: paused)
POST /api/speed           set the pacing, sim seconds per real second, 0.1 to 20 (JSON: speed)
POST /api/graph           save an edited road graph (GeoJSON) to the site file and restart
Anything else is served as a static file from the project root. Binds to localhost only.
"""

from __future__ import annotations

import json
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .clock import SimClock
from .config import Scenario
from .graph import GraphError, RoadGraph, parse_geojson, refit_lengths
from .models import ATTACK_TYPES, Event, Fault, FaultType
from .output.base import OutputAdapter
from .sim import Simulation


class _ListAdapter(OutputAdapter):
    def __init__(self, sink: list[dict]):
        self.sink = sink

    def emit(self, event: Event) -> None:
        self.sink.append(event.model_dump())


class Live:
    MAX_EVENTS = 100_000  # roughly 15 minutes of events at the default speed; viewers only need the latest state

    def __init__(self, sc: Scenario, graph: RoadGraph, site_path: Path | None = None, bridge=None):
        self.sc = sc
        self.bridge = bridge
        self.site_path = site_path or sc.site_path()
        self.lock = threading.Lock()
        self.epoch = 0  # bumped on every restart so viewers know to drop their state
        self.paused = False
        self._start(graph)

    def _start(self, graph: RoadGraph) -> None:
        self.graph = graph
        self.events: list[dict] = []
        self.base = 0  # absolute index of events[0]; old events are dropped so long runs stay bounded
        self.clock = SimClock(self.sc.tick_s, self.sc.speed, self.sc.start_time)
        self.sim = Simulation(self.sc, graph, _ListAdapter(self.events), self.clock, bridge=self.bridge)
        self.manual = 0
        if self.paused:
            self.sim.step()  # show the initial positions while paused

    def _trim(self) -> None:
        if len(self.events) > self.MAX_EVENTS:
            drop = len(self.events) // 2
            del self.events[:drop]
            self.base += drop

    def set_paused(self, paused: bool) -> None:
        with self.lock:
            if self.paused and not paused:
                self.clock.resume()  # restart real-time pacing from now, no catch-up burst
            self.paused = paused

    def set_speed(self, speed: float) -> None:
        if not 0.1 <= speed <= 20:
            raise ValueError("speed must be between 0.1 and 20")
        with self.lock:
            self.sc = self.sc.model_copy(update={"speed": speed})  # kept across restarts
            self.clock.speed = speed
            self.clock._t0 = time.monotonic() - self.clock.now / speed  # re-anchor pacing, no catch-up burst

    def set_trucks(self, n: int) -> None:
        if not 1 <= n <= 9:
            raise ValueError("trucks must be between 1 and 9")
        with self.lock:
            self.sc = self.sc.model_copy(update={"trucks": n})
            self.epoch += 1
            self._start(self.graph)

    def save_graph(self, data: dict) -> None:
        """Validate an edited GeoJSON graph, write it to the site file and restart the simulation.

        Raises GraphError (nothing written) if the graph is invalid.
        """
        refit_lengths(data)
        graph = RoadGraph(*parse_geojson(data))  # validates
        tmp = self.site_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1) + "\n")
        tmp.replace(self.site_path)
        with self.lock:
            self.epoch += 1
            self._start(graph)

    def run(self) -> None:
        while self.clock.now <= self.sc.duration_s:
            if self.paused:
                time.sleep(0.05)
                continue
            with self.lock:
                self.sim.step()
                self._trim()
            self.clock.advance()  # sleeps for pacing, so outside the lock

    def inject(self, spec: dict) -> Fault:
        with self.lock:
            self.manual += 1
            f = Fault(id=f"M{self.manual:02d}", at=self.clock.now, **spec)
            self.sim.faults.add(f)
            return f

    def info(self) -> dict:
        with self.lock:
            return self._info()

    def _info(self) -> dict:
        out: dict[str, list[str]] = {}
        for t in FaultType:
            if t.value in ATTACK_TYPES:
                continue  # attacks are scenario content, not something the viewer's trigger panel injects
            for target in self.sim.faults.targets:
                probe = Fault(id="probe", at=0, type=t, target=target, value_ms=1, value_pct=1)
                try:
                    self.sim.faults.add(probe)
                except ValueError:
                    continue
                self.sim.faults.pending.remove(probe)
                out.setdefault(t.value, []).append(target)
        return {"faults": out, "trucks": self.sc.trucks, "tower_range_m": self.sc.tower_range_m}


class _Handler(SimpleHTTPRequestHandler):
    live: Live

    def log_message(self, *_a) -> None:
        pass

    def end_headers(self) -> None:  # the viewer is edited often: always revalidate instead of showing a cached copy
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _json(self, obj, code: int = 200) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path, _, query = self.path.partition("?")
        if path == "/api/info":
            return self._json(self.live.info())
        if path == "/api/site":
            return self._json(json.loads(self.live.site_path.read_text()))
        if path == "/api/events":
            since = int(dict(q.split("=") for q in query.split("&") if "=" in q).get("since", 0))
            with self.live.lock:
                ev = self.live.events[max(0, since - self.live.base):]
                nxt = self.live.base + len(self.live.events)
            return self._json({"events": ev, "next": nxt, "epoch": self.live.epoch,
                               "paused": self.live.paused, "speed": self.live.clock.speed})
        super().do_GET()

    def do_POST(self) -> None:
        # Requiring application/json forces a CORS preflight, so other websites cannot post here.
        if self.path not in ("/api/fault", "/api/graph", "/api/pause", "/api/settings", "/api/speed") \
                or self.headers.get("Content-Type") != "application/json":
            return self._json({"error": "not found"}, 404)
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            if self.path == "/api/pause":
                self.live.set_paused(bool(body["paused"]))
                return self._json({"ok": True, "paused": self.live.paused})
            if self.path == "/api/speed":
                self.live.set_speed(float(body["speed"]))
                return self._json({"ok": True})
            if self.path == "/api/settings":
                self.live.set_trucks(int(body["trucks"]))
                return self._json({"ok": True})
            if self.path == "/api/graph":
                self.live.save_graph(body)
                return self._json({"ok": True})
            f = self.live.inject(body)
        except (ValueError, TypeError, KeyError, GraphError) as e:  # includes json and pydantic errors
            return self._json({"error": str(e)}, 400)
        self._json({"ok": True, "fault_id": f.id, "at": f.at})


def serve(sc: Scenario, graph: RoadGraph, port: int = 8765, root: Path | None = None,
          hours: float | None = None, bridge=None) -> None:
    live = Live(sc, graph, bridge=bridge)
    if bridge:
        bridge.start()
        print(f"Modbus TCP on {bridge.host}:{bridge.port}" + (" (NOT loopback)" if bridge.exposed else ""))
    handler = partial(type("H", (_Handler,), {"live": live}), directory=str(root or Path.cwd()))
    threading.Thread(target=live.run, daemon=True).start()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
    if hours:
        threading.Timer(hours * 3600, httpd.shutdown).start()
    print(f"HaulSim live at http://localhost:{port}/viewer/index.html (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if bridge:
            bridge.close()
