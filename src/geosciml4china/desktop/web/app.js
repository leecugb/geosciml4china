/* global maplibregl, QWebChannel, qt, G4CEditing */
(function () {
  "use strict";

  const state = {
    bridge: null, map: null, snapshot: null, selected: null,
    tool: "browse", drag: null, loaded: false, committing: false,
    layerIndex: {}, visibility: {}, fittedProject: null, ignoreClick: false,
    styleGeneration: 0, applying: false, appliedRevision: null, appliedDocumentRevision: null,
  };
  const notice = document.getElementById("notice");
  const mode = document.getElementById("mode");

  function show(message, isError) {
    notice.textContent = message || "";
    notice.classList.toggle("error", Boolean(isError));
  }
  function report(error) {
    const message = error && error.message ? error.message : String(error);
    show(message, true);
    if (state.bridge) state.bridge.reportMapError(error && error.stack ? String(error.stack) : message);
    else console.error(message);
  }
  function clone(value) { return JSON.parse(JSON.stringify(value)); }
  function sourceId(key) { return "g4c-" + key; }

  function call(method) {
    const args = Array.prototype.slice.call(arguments, 1);
    return new Promise(function (resolve, reject) {
      if (!state.bridge || typeof state.bridge[method] !== "function") {
        reject(new Error("Python 桥接尚未就绪")); return;
      }
      args.push(function (raw) {
        try { resolve(typeof raw === "string" ? JSON.parse(raw) : raw); }
        catch (error) { reject(error); }
      });
      state.bridge[method].apply(state.bridge, args);
    });
  }

  function selectedFeature() {
    if (!state.selected || !state.layerIndex[state.selected.layerKey]) return null;
    const collection = state.layerIndex[state.selected.layerKey].geojson;
    return collection.features.find(function (feature) {
      return String(feature.properties.G4C_ID) === state.selected.featureId;
    }) || null;
  }

  function setDraftFeature(geometry) {
    const feature = selectedFeature();
    if (!feature) return;
    const layer = state.layerIndex[state.selected.layerKey];
    const data = clone(layer.geojson);
    const draft = data.features.find(function (item) { return String(item.properties.G4C_ID) === state.selected.featureId; });
    draft.geometry = clone(geometry);
    state.map.getSource(sourceId(layer.key)).setData(data);
    refreshHandles(geometry);
  }

  function paintLayerIds() {
    if (!state.snapshot) return [];
    const ids = [];
    state.snapshot.style.layers.forEach(function (layer) {
      if (layer.source && layer.id.indexOf("g4c-") === 0 && layer.id.indexOf("-selected") < 0) ids.push(layer.id);
    });
    return ids.filter(function (id) { return state.map.getLayer(id); });
  }

  function updateSelectionVisuals() {
    if (!state.map || !state.map.isStyleLoaded()) return;
    const selected = state.selected;
    Object.keys(state.layerIndex).forEach(function (key) {
      const source = sourceId(key);
      if (!state.map.getSource(source)) return;
      if (state.map.getLayer(source + "-selected")) {
        state.map.setFilter(source + "-selected", ["==", ["id"], selected && selected.layerKey === key ? selected.featureId : ""]);
      }
    });
    if (selected && state.map.getSource(sourceId(selected.layerKey))) {
      try {
        state.map.setFeatureState({source: sourceId(selected.layerKey), id: selected.featureId}, {selected: true});
      } catch (error) { /* Source may still be loading; idle will retry. */ }
    }
  }

  function clearSelection() {
    if (state.selected && state.map && state.map.getSource(sourceId(state.selected.layerKey))) {
      try {
        state.map.setFeatureState({
          source: sourceId(state.selected.layerKey), id: state.selected.featureId,
        }, {selected: false});
      } catch (error) { /* no-op */ }
    }
    state.selected = null;
    updateSelectionVisuals();
    refreshHandles(null);
    if (state.bridge) state.bridge.clearSelection();
  }

  function selectRendered(feature) {
    if (!feature || !state.snapshot) return;
    const source = feature.source;
    const layerKey = Object.keys(state.layerIndex).find(function (key) { return sourceId(key) === source; });
    if (!layerKey) return;
    clearSelection();
    const layer = state.layerIndex[layerKey];
    const featureId = String(feature.properties.G4C_ID || feature.id);
    state.selected = {layerKey: layerKey, featureId: featureId, semantic: layer.semantic};
    updateSelectionVisuals();
    refreshHandles(null);
    if (layer.semantic) {
      call("selectSemanticFeature", JSON.stringify(feature.properties)).catch(report);
    } else {
      call("selectFeature", layerKey, featureId).then(function (result) {
        if (!result.ok) report(result.error);
      }).catch(report);
    }
  }

  function ensureEditSources() {
    if (!state.map.getSource("g4c-edit-vertices")) {
      state.map.addSource("g4c-edit-vertices", {type: "geojson", data: {type: "FeatureCollection", features: []}});
      state.map.addLayer({id: "g4c-edit-vertex-circle", type: "circle", source: "g4c-edit-vertices", paint: {
        "circle-radius": 6, "circle-color": "#ffffff", "circle-stroke-color": "#1565c0", "circle-stroke-width": 2,
      }});
    }
    if (!state.map.getSource("g4c-edit-midpoints")) {
      state.map.addSource("g4c-edit-midpoints", {type: "geojson", data: {type: "FeatureCollection", features: []}});
      state.map.addLayer({id: "g4c-edit-midpoint-circle", type: "circle", source: "g4c-edit-midpoints", paint: {
        "circle-radius": 4, "circle-color": "#90caf9", "circle-stroke-color": "#1565c0", "circle-stroke-width": 1,
      }});
    }
  }

  function refreshHandles(geometryOverride) {
    if (!state.map || !state.map.isStyleLoaded()) return;
    ensureEditSources();
    const feature = selectedFeature();
    const geometry = geometryOverride || (feature && feature.geometry);
    const visible = Boolean(
      state.tool === "vertices" && feature && geometry &&
      !state.selected.semantic && feature.properties._g4c_editable &&
      state.visibility[state.selected.layerKey] !== false
    );
    let handles = {vertices: [], midpoints: []};
    if (visible) {
      try { handles = G4CEditing.handles(geometry); }
      catch (error) { show(error.message, true); }
    }
    const vertices = handles.vertices.map(function (handle) {
      return {type: "Feature", geometry: {type: "Point", coordinates: handle.coordinates}, properties: {index: handle.index}};
    });
    const midpoints = handles.midpoints.map(function (handle) {
      return {type: "Feature", geometry: {type: "Point", coordinates: handle.coordinates}, properties: {segment: handle.segment}};
    });
    state.map.getSource("g4c-edit-vertices").setData({type: "FeatureCollection", features: vertices});
    state.map.getSource("g4c-edit-midpoints").setData({type: "FeatureCollection", features: midpoints});
    state.map.setLayoutProperty("g4c-edit-vertex-circle", "visibility", visible ? "visible" : "none");
    state.map.setLayoutProperty("g4c-edit-midpoint-circle", "visibility", visible ? "visible" : "none");
    state.map.moveLayer("g4c-edit-midpoint-circle");
    state.map.moveLayer("g4c-edit-vertex-circle");
  }

  function removeSource(key) {
    const id = sourceId(key);
    state.map.getStyle().layers.slice().forEach(function (layer) {
      if (layer.source === id) state.map.removeLayer(layer.id);
    });
    if (state.map.getSource(id)) state.map.removeSource(id);
  }

  function loadNativeImage(name, resource) {
    if (state.map.hasImage(name)) return Promise.resolve({name: name, ok: true});
    return new Promise(function (resolve) {
      const image = new Image();
      image.onload = function () {
        try {
          state.map.addImage(name, image, {pixelRatio: resource.pixelRatio || 1});
          resolve({name: name, ok: true});
        } catch (error) { resolve({name: name, ok: false, error: error.message}); }
      };
      image.onerror = function () { resolve({name: name, ok: false, error: "PNG 解码失败"}); };
      image.src = resource.dataUrl;
    });
  }

  function imageSafeSpec(rawSpec, failedImages) {
    const spec = clone(rawSpec);
    if (!failedImages.length) return spec;
    const failed = ["literal", failedImages];
    if (spec.id.endsWith("-symbol")) {
      spec.filter = ["all", spec.filter || true, ["!", ["in", ["get", "_native_icon"], failed]]];
    } else if (spec.id.endsWith("-pattern")) {
      spec.filter = ["all", spec.filter || true, ["!", ["in", ["get", "_native_fill_pattern"], failed]]];
    } else if (spec.id.endsWith("-circle") && spec.paint && spec.paint["circle-radius"] === 4) {
      spec.filter = ["any", spec.filter || true, [
        "all", ["==", ["get", "_native_visible"], true],
        ["in", ["get", "_native_icon"], failed],
      ]];
    }
    return spec;
  }

  async function applySnapshot(snapshot) {
    const generation = ++state.styleGeneration;
    state.applying = true;
    state.snapshot = snapshot;
    try {
      await applySnapshotCurrent(snapshot, generation);
    } finally {
      if (generation === state.styleGeneration) state.applying = false;
    }
  }

  async function applySnapshotCurrent(snapshot, generation) {
    const imageResults = await Promise.allSettled(Object.keys(snapshot.images || {}).map(function (name) {
      return loadNativeImage(name, snapshot.images[name]).catch(function (error) {
        return {name: name, ok: false, error: error.message || String(error)};
      });
    }));
    if (generation !== state.styleGeneration) return;
    const failedImages = [];
    imageResults.forEach(function (result) {
      const value = result.status === "fulfilled" ? result.value : {ok: false, error: String(result.reason)};
      if (!value.ok) {
        failedImages.push(value.name);
        if (state.bridge) state.bridge.reportMapError("SLIB 图片降级：" + value.name + " · " + value.error);
      }
    });
    const nextIndex = {};
    (snapshot.layers || []).forEach(function (layer) { nextIndex[layer.key] = layer; });
    Object.keys(state.layerIndex).forEach(function (key) {
      if (!nextIndex[key]) removeSource(key);
    });
    (snapshot.layers || []).forEach(function (layer) {
      const id = sourceId(layer.key);
      snapshot.style.layers.filter(function (spec) { return spec.source === id; }).forEach(function (spec) {
        if (state.map.getLayer(spec.id)) state.map.removeLayer(spec.id);
      });
      if (state.map.getSource(id)) state.map.getSource(id).setData(layer.geojson);
      else state.map.addSource(id, {type: "geojson", data: layer.geojson, promoteId: "G4C_ID"});
      snapshot.style.layers.filter(function (spec) { return spec.source === id; }).forEach(function (rawSpec) {
        const spec = imageSafeSpec(rawSpec, failedImages);
        state.map.addLayer(spec);
        if (state.visibility[layer.key] === false) state.map.setLayoutProperty(spec.id, "visibility", "none");
      });
    });
    state.layerIndex = nextIndex;
    if (state.selected && !selectedFeature()) state.selected = null;
    updateSelectionVisuals();
    refreshHandles(null);
    const project = snapshot.project;
    if (project) {
      const native = snapshot.nativeStyle || {mode: "fallback"};
      const degraded = Object.values(native.layers || {}).reduce(function (sum, layer) {
        return sum + (layer.approx || 0) + (layer.unsupported || 0);
      }, 0);
      const flags = [
        project.dirty ? "未保存" : "已保存",
        project.productsStale ? "语义产品过期" : "语义产品当前",
        native.mode === "slib" ? "SLIB 原生预览" : "简化预览",
      ];
      if (degraded) flags.push("降级 " + degraded);
      if (failedImages.length) flags.push("图片失败 " + failedImages.length);
      const messages = (snapshot.warnings || []).slice();
      show("revision " + project.revision + " · " + flags.join(" · ") + (messages.length ? "\n" + messages.join("\n") : ""), messages.length > 0 || failedImages.length > 0);
      if (state.fittedProject !== project.id) {
        fitMap();
        state.fittedProject = project.id;
      }
    } else show("请导入 MapGIS 文件或打开 G4C 工程", false);
    state.appliedRevision = snapshot.styleRevision || 0;
    state.appliedDocumentRevision = project ? project.revision : null;
    state.applying = false;
    state.map.once("idle", function () { updateSelectionVisuals(); refreshHandles(null); });
  }

  function fitMap() {
    if (!state.snapshot) return;
    const bounds = [];
    state.snapshot.layers.forEach(function (layer) {
      if (state.visibility[layer.key] === false || !layer.bounds) return;
      const b = layer.bounds;
      if (b.length === 4 && b.every(Number.isFinite)) bounds.push(b);
    });
    if (!bounds.length) { show("没有可定位的 WGS84 图层；请检查 CRS", true); return; }
    const result = [
      Math.min.apply(null, bounds.map(function (b) { return b[0]; })),
      Math.min.apply(null, bounds.map(function (b) { return b[1]; })),
      Math.max.apply(null, bounds.map(function (b) { return b[2]; })),
      Math.max.apply(null, bounds.map(function (b) { return b[3]; })),
    ];
    if (Math.abs(result[2] - result[0]) < 1e-10) { result[0] -= 0.002; result[2] += 0.002; }
    if (Math.abs(result[3] - result[1]) < 1e-10) { result[1] -= 0.002; result[3] += 0.002; }
    state.map.fitBounds(result, {padding: 45, duration: 0, maxZoom: 13});
  }

  function commitGeometry(geometry) {
    if (!state.selected || state.committing) return Promise.resolve();
    const selection = clone(state.selected);
    const revision = state.snapshot.project.revision;
    state.committing = true;
    return call("applyGeometry", selection.layerKey, selection.featureId, revision, JSON.stringify(geometry))
      .then(function (result) {
        if (!result.ok) {
          report(result.error || "几何编辑被拒绝");
          applySnapshot(state.snapshot);
        } else if (!result.changed) applySnapshot(state.snapshot);
      })
      .catch(function (error) { report(error); applySnapshot(state.snapshot); })
      .finally(function () { state.committing = false; });
  }

  function dragMove(event) {
    if (!state.drag) return;
    try {
      const lngLat = [event.lngLat.lng, event.lngLat.lat];
      state.drag.draft = G4CEditing.moveVertex(state.drag.original, state.drag.index, lngLat);
      state.drag.moved = true;
      setDraftFeature(state.drag.draft);
    } catch (error) { show(error.message, true); }
  }

  function dragEnd() {
    if (!state.drag) return;
    const draft = state.drag;
    state.drag = null;
    state.map.off("mousemove", dragMove);
    state.map.off("mouseup", dragEnd);
    state.map.dragPan.enable();
    state.ignoreClick = true;
    setTimeout(function () { state.ignoreClick = false; }, 80);
    if (draft.moved) commitGeometry(draft.draft);
  }

  function vertexMouseDown(event) {
    if (state.tool !== "vertices" || state.committing || !state.selected) return;
    const feature = selectedFeature();
    if (!feature || !feature.properties._g4c_editable) return;
    event.preventDefault();
    state.ignoreClick = true;
    state.drag = {original: clone(feature.geometry), draft: clone(feature.geometry), index: event.features[0].properties.index, moved: false};
    state.map.dragPan.disable();
    state.map.on("mousemove", dragMove);
    state.map.on("mouseup", dragEnd);
  }

  function vertexClick(event) {
    if (state.tool !== "vertices" || !event.originalEvent.altKey) return;
    event.preventDefault();
    const feature = selectedFeature();
    try {
      const geometry = G4CEditing.deleteVertex(feature.geometry, event.features[0].properties.index);
      commitGeometry(geometry);
    } catch (error) { report(error); }
  }

  function midpointClick(event) {
    if (state.tool !== "vertices") return;
    event.preventDefault();
    const feature = selectedFeature();
    try {
      const inserted = G4CEditing.insertVertex(feature.geometry, event.features[0].properties.segment);
      commitGeometry(inserted.geometry);
    } catch (error) { report(error); }
  }

  function bindMapEvents() {
    state.map.on("click", function (event) {
      if (state.ignoreClick || state.drag) return;
      const layers = paintLayerIds();
      if (!layers.length) return;
      const features = state.map.queryRenderedFeatures(event.point, {layers: layers});
      if (features.length) selectRendered(features[0]);
    });
    state.map.on("mousedown", "g4c-edit-vertex-circle", vertexMouseDown);
    state.map.on("click", "g4c-edit-vertex-circle", vertexClick);
    state.map.on("click", "g4c-edit-midpoint-circle", midpointClick);
    ["g4c-edit-vertex-circle", "g4c-edit-midpoint-circle"].forEach(function (id) {
      state.map.on("mouseenter", id, function () { state.map.getCanvas().style.cursor = "move"; });
      state.map.on("mouseleave", id, function () { state.map.getCanvas().style.cursor = ""; });
    });
    state.map.on("error", function (event) {
      if (event && event.error) report(event.error);
    });
  }

  function connectBridge() {
    if (typeof qt === "undefined" || typeof QWebChannel === "undefined") {
      show("请在 G4C 桌面应用中打开本地地图；QWebChannel 不可用", true);
      return;
    }
    new QWebChannel(qt.webChannelTransport, function (channel) {
      state.bridge = channel.objects.g4cBridge;
      if (!state.bridge) { report("未注册 g4cBridge"); return; }
      state.bridge.documentChanged.connect(function (raw) {
        try { applySnapshot(JSON.parse(raw)).catch(report); } catch (error) { report(error); }
      });
      state.bridge.toolChanged.connect(function (tool) {
        state.tool = tool;
        mode.textContent = tool === "vertices" ? "编辑节点 · 拖动 / 中点插入 / Alt+单击删除" : "浏览 / 选择";
        refreshHandles(null);
      });
      state.bridge.visibilityChanged.connect(function (key, visible) {
        state.visibility[key] = visible;
        const id = sourceId(key);
        state.map.getStyle().layers.forEach(function (layer) {
          if (layer.source === id) state.map.setLayoutProperty(layer.id, "visibility", visible ? "visible" : "none");
        });
        refreshHandles(null);
      });
      state.bridge.fitMapRequested.connect(fitMap);
      state.bridge.setMapReady(true, "本地 MapLibre 与 QWebChannel 已就绪");
      call("getSnapshot").then(applySnapshot).catch(report);
    });
  }

  function initialise() {
    try {
      state.map = new maplibregl.Map({
        container: "map",
        style: {version: 8, sources: {}, layers: [{id: "background", type: "background", paint: {"background-color": "#f4f1ea"}}]},
        center: [105, 35], zoom: 3, attributionControl: false,
        dragRotate: false, pitchWithRotate: false, renderWorldCopies: false,
      });
      state.map.addControl(new maplibregl.NavigationControl({showCompass: false}), "bottom-right");
      state.map.addControl(new maplibregl.ScaleControl({unit: "metric"}), "bottom-left");
      state.map.on("load", function () {
        state.loaded = true;
        ensureEditSources();
        bindMapEvents();
        connectBridge();
      });
    } catch (error) { report(error); }
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      if (state.drag) {
        state.map.off("mousemove", dragMove);
        state.map.off("mouseup", dragEnd);
        const original = state.drag.original;
        state.drag = null;
        state.map.dragPan.enable();
        setDraftFeature(original);
      } else clearSelection();
    });
  }

  window.g4cApp = {
    state: state,
    applySnapshot: applySnapshot,
    fitMap: fitMap,
    selectRendered: selectRendered,
    getReady: function () {
      const project = state.snapshot && state.snapshot.project;
      return state.loaded && Boolean(state.bridge) && Boolean(state.snapshot) &&
        !state.applying && state.appliedRevision === (state.snapshot.styleRevision || 0) &&
        state.appliedDocumentRevision === (project ? project.revision : null) && state.map.loaded();
    },
  };
  initialise();
}());
