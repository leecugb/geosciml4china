/* Pure geometry editing helpers.  No MapLibre, DOM, disk or network access. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.G4CEditing = api;
}(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function clone(value) { return JSON.parse(JSON.stringify(value)); }
  function same2(a, b) { return a && b && a[0] === b[0] && a[1] === b[1]; }
  function coordinate(value) {
    if (!Array.isArray(value) || value.length < 2 ||
        !Number.isFinite(value[0]) || !Number.isFinite(value[1])) {
      throw new Error("节点坐标必须为有限数值");
    }
    return value.slice();
  }
  function movedCoordinate(oldValue, newValue) {
    const next = coordinate(newValue);
    if (oldValue.length > 2 && next.length === 2) return next.concat(oldValue.slice(2));
    return next;
  }
  function midpoint(a, b) {
    return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  }

  function validate(geometry) {
    if (!geometry || !["Point", "LineString", "Polygon"].includes(geometry.type)) {
      throw new Error("首版仅支持 Point、LineString 和简单 Polygon");
    }
    if (geometry.type === "Point") {
      coordinate(geometry.coordinates);
      return true;
    }
    if (geometry.type === "LineString") {
      if (!Array.isArray(geometry.coordinates) || geometry.coordinates.length < 2) {
        throw new Error("线至少需要两个节点");
      }
      geometry.coordinates.forEach(coordinate);
      return true;
    }
    if (!Array.isArray(geometry.coordinates) || geometry.coordinates.length !== 1) {
      throw new Error("首版面编辑仅支持一个外环，不支持带洞面");
    }
    const ring = geometry.coordinates[0];
    if (!Array.isArray(ring) || ring.length < 4) throw new Error("面环至少需要四个闭合坐标");
    ring.forEach(coordinate);
    if (!same2(ring[0], ring[ring.length - 1])) throw new Error("面环必须闭合");
    const distinct = new Set(ring.slice(0, -1).map(function (c) { return c[0] + "," + c[1]; }));
    if (distinct.size < 3) throw new Error("面环至少需要三个不同节点");
    return true;
  }

  function moveVertex(geometry, index, newCoordinate) {
    validate(geometry);
    const result = clone(geometry);
    if (result.type === "Point") {
      if (index !== 0) throw new Error("点只有节点 0");
      result.coordinates = movedCoordinate(result.coordinates, newCoordinate);
    } else if (result.type === "LineString") {
      if (index < 0 || index >= result.coordinates.length) throw new Error("线节点索引越界");
      result.coordinates[index] = movedCoordinate(result.coordinates[index], newCoordinate);
    } else {
      const ring = result.coordinates[0];
      const count = ring.length - 1;
      if (index < 0 || index >= count) throw new Error("面节点索引越界");
      ring[index] = movedCoordinate(ring[index], newCoordinate);
      if (index === 0) ring[ring.length - 1] = ring[0].slice();
    }
    validate(result);
    return result;
  }

  function insertVertex(geometry, segment, atCoordinate) {
    validate(geometry);
    if (geometry.type === "Point") throw new Error("点不能插入中间节点");
    const result = clone(geometry);
    const coordinates = result.type === "Polygon" ? result.coordinates[0] : result.coordinates;
    const segmentCount = coordinates.length - 1;
    if (segment < 0 || segment >= segmentCount) throw new Error("线段索引越界");
    const at = atCoordinate ? coordinate(atCoordinate) : midpoint(coordinates[segment], coordinates[segment + 1]);
    coordinates.splice(segment + 1, 0, at);
    if (result.type === "Polygon") coordinates[coordinates.length - 1] = coordinates[0].slice();
    validate(result);
    return {geometry: result, index: segment + 1};
  }

  function deleteVertex(geometry, index) {
    validate(geometry);
    if (geometry.type === "Point") throw new Error("点不能删除唯一节点");
    const result = clone(geometry);
    if (result.type === "LineString") {
      if (result.coordinates.length <= 2) throw new Error("线至少需要两个节点");
      if (index < 0 || index >= result.coordinates.length) throw new Error("线节点索引越界");
      result.coordinates.splice(index, 1);
    } else {
      const ring = result.coordinates[0];
      if (ring.length <= 4) throw new Error("面至少需要三个不同节点");
      if (index < 0 || index >= ring.length - 1) throw new Error("面节点索引越界");
      ring.splice(index, 1);
      ring[ring.length - 1] = ring[0].slice();
    }
    validate(result);
    return result;
  }

  function handles(geometry) {
    validate(geometry);
    if (geometry.type === "Point") return {vertices: [{index: 0, coordinates: geometry.coordinates}], midpoints: []};
    const coordinates = geometry.type === "Polygon" ? geometry.coordinates[0] : geometry.coordinates;
    const limit = geometry.type === "Polygon" ? coordinates.length - 1 : coordinates.length;
    const vertices = coordinates.slice(0, limit).map(function (c, index) {
      return {index: index, coordinates: c};
    });
    const midpoints = [];
    for (let i = 0; i < coordinates.length - 1; i += 1) {
      midpoints.push({segment: i, coordinates: midpoint(coordinates[i], coordinates[i + 1])});
    }
    return {vertices: vertices, midpoints: midpoints};
  }

  return {
    clone: clone, validate: validate, moveVertex: moveVertex,
    insertVertex: insertVertex, deleteVertex: deleteVertex,
    handles: handles, midpoint: midpoint,
  };
}));
