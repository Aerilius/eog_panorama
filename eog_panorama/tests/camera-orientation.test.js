const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');

const viewerPath = path.join(__dirname, '..', 'eog_panorama.htm');
const viewerSource = fs.readFileSync(viewerPath, 'utf8');

function extractFunction(name) {
  const start = viewerSource.indexOf(`function ${name}(`);
  assert.notEqual(start, -1, `Could not find ${name} in the viewer`);

  const bodyStart = viewerSource.indexOf('{', start);
  let depth = 0;
  for (let index = bodyStart; index < viewerSource.length; index += 1) {
    if (viewerSource[index] === '{') depth += 1;
    if (viewerSource[index] === '}') {
      depth -= 1;
      if (depth === 0) return viewerSource.slice(start, index + 1);
    }
  }

  assert.fail(`Could not find the end of ${name}`);
}

const { get_position: getPosition, offset_position_by_fraction: offsetPosition } =
  new Function(
    `${extractFunction('get_position')};` +
    `${extractFunction('offset_position_by_fraction')};` +
    'return { get_position, offset_position_by_fraction };'
  )();

test('maps zero heading and nonzero pitch to longitude and latitude radians', () => {
  assert.deepEqual(getPosition({
    initial_heading: 0,
    initial_pitch: 30,
    cropped_width: 400,
    cropped_height: 200
  }), {
    longitude: 0,
    latitude: Math.PI / 6
  });
});

test('maps nonzero heading and zero pitch to longitude and latitude radians', () => {
  assert.deepEqual(getPosition({
    initial_heading: 90,
    initial_pitch: 0
  }), {
    longitude: Math.PI / 2,
    latitude: 0
  });
});

test('falls back to the cropped image center when either angle is absent', () => {
  assert.deepEqual(getPosition({
    initial_heading: 90,
    cropped_width: 400,
    cropped_height: 200
  }), {
    x: 200,
    y: 100
  });
});

test('offsets zero-valued angular and image coordinates without dropping them', () => {
  assert.deepEqual(offsetPosition({
    latitude: 0,
    longitude: 0,
    x: 0,
    y: 0
  }, 0.02, 0.01), {
    latitude: 0,
    longitude: 0,
    x: 0,
    y: 0
  });
});

test('applies fractional offsets to nonzero coordinates', () => {
  assert.deepEqual(offsetPosition({
    latitude: 1,
    longitude: 2,
    x: 100,
    y: 200
  }, 0.02, 0.01), {
    latitude: 1.02,
    longitude: 2.02,
    x: 102,
    y: 202
  });
});
