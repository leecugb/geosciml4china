import * as maplibregl from "./vendor/maplibre-gl.mjs";

// MapLibre 6 uses an explicit module worker for non-HTTP local resources.
maplibregl.setWorkerUrl(new URL("./vendor/maplibre-gl-worker.mjs", import.meta.url).href);
window.maplibregl = maplibregl;
await import("./app.js");
