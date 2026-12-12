const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const editing = require(path.join(
  __dirname, '..', '..', 'src', 'geosciml4china', 'desktop', 'web', 'editing.js'
));

const line = () => ({type: 'LineString', coordinates: [[0, 0], [1, 1], [2, 0]]});
const polygon = () => ({type: 'Polygon', coordinates: [[[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]]});

test('point move and line move are immutable', () => {
  const point = {type: 'Point', coordinates: [1, 2, 8]};
  const moved = editing.moveVertex(point, 0, [3, 4]);
  assert.deepEqual(moved.coordinates, [3, 4, 8]);
  assert.deepEqual(point.coordinates, [1, 2, 8]);
  const source = line();
  const changed = editing.moveVertex(source, 1, [1, 3]);
  assert.deepEqual(changed.coordinates[1], [1, 3]);
  assert.deepEqual(source.coordinates[1], [1, 1]);
});

test('line insertion, midpoint handles and minimum vertices', () => {
  const source = line();
  const inserted = editing.insertVertex(source, 1);
  assert.deepEqual(inserted.geometry.coordinates, [[0, 0], [1, 1], [1.5, 0.5], [2, 0]]);
  assert.equal(inserted.index, 2);
  assert.equal(editing.handles(source).midpoints.length, 2);
  const removed = editing.deleteVertex(source, 1);
  assert.equal(removed.coordinates.length, 2);
  assert.throws(() => editing.deleteVertex(removed, 0), /至少需要两个/);
});

test('polygon insertion preserves closure and first-node edits update both ends', () => {
  const source = polygon();
  const inserted = editing.insertVertex(source, 3).geometry;
  assert.equal(inserted.coordinates[0].length, 6);
  assert.deepEqual(inserted.coordinates[0][0], inserted.coordinates[0][5]);
  const moved = editing.moveVertex(source, 0, [-1, -1]);
  assert.deepEqual(moved.coordinates[0][0], [-1, -1]);
  assert.deepEqual(moved.coordinates[0][4], [-1, -1]);
});

test('polygon delete cannot create a degenerate ring', () => {
  const source = polygon();
  const removed = editing.deleteVertex(source, 0);
  assert.equal(removed.coordinates[0].length, 4);
  assert.deepEqual(removed.coordinates[0][0], removed.coordinates[0][3]);
  assert.throws(() => editing.deleteVertex(removed, 1), /至少需要三个/);
});

test('unsupported geometries and nonfinite coordinates fail closed', () => {
  assert.throws(() => editing.validate({type: 'MultiPoint', coordinates: [[0, 0]]}), /仅支持/);
  assert.throws(() => editing.moveVertex(line(), 0, [NaN, 2]), /有限/);
  assert.throws(() => editing.validate({type: 'Polygon', coordinates: [[[0, 0], [1, 0], [0, 0]]]}), /至少需要四个/);
  assert.throws(() => editing.validate({type: 'Polygon', coordinates: [[[0, 0], [1, 0], [0, 1], [1, 1]]]}), /闭合/);
});
