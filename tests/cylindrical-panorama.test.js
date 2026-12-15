const assert = require('node:assert/strict');
const test = require('node:test');
const cylindricalPanorama = require('../eog_panorama/cylindrical-panorama.js');
const THREE = require('../eog_panorama/three.js/three.js');

const exampleMetadata = {
    projection: 'cylindrical',
    full_width: 12519,
    full_height: 6990,
    cropped_width: 12519,
    cropped_height: 2000,
    cropped_x: 0,
    cropped_y: 2745
};

test('only explicit cylindrical projection metadata selects the cylindrical path', () => {
    assert.equal(cylindricalPanorama.isCylindrical(exampleMetadata), true);
    assert.equal(cylindricalPanorama.isCylindrical({ projection: 'equirectangular' }), false);
    assert.equal(cylindricalPanorama.isCylindrical({}), false);
});

test('example GPano crop defines full-width geometry and its vertical field of view', () => {
    const params = cylindricalPanorama.getGeometryParameters(exampleMetadata);
    const expectedFov = Math.PI * 2000 / 6990;

    assert.equal(params.thetaLength, 2 * Math.PI);
    assert.equal(params.verticalFov, expectedFov);
    assert.equal(params.height, 200 * Math.tan(expectedFov / 2));
    assert.deepEqual(params.longitudeRange, null);
    const expectedLatitudeRange = [
        Math.PI / 2 - Math.PI * 4745 / 6990,
        Math.PI / 2 - Math.PI * 2745 / 6990
    ];
    assert.ok(params.latitudeRange.every(
        (latitude, index) => Math.abs(latitude - expectedLatitudeRange[index]) < 1e-12
    ));
});

test('geometry UVs sample only the metadata crop', () => {
    const metadata = {
        projection: 'cylindrical',
        full_width: 10,
        full_height: 20,
        cropped_width: 4,
        cropped_height: 6,
        cropped_x: 2,
        cropped_y: 4
    };

    const geometry = cylindricalPanorama.createGeometry(THREE, metadata);
    const uvArray = geometry.attributes.uv.array;
    const lastRow = (128 + 1) * 2;
    const assertClose = (actual, expected) => {
        assert.ok(Math.abs(actual - expected) < 1e-6);
    };

    assert.equal(geometry.type, 'CylinderBufferGeometry');
    assert.equal(geometry.parameters.openEnded, true);
    assertClose(uvArray[0], 0.2);
    assertClose(uvArray[1], 0.8);
    assertClose(uvArray[256], 0.6);
    assertClose(uvArray[257], 0.8);
    assertClose(uvArray[lastRow], 0.2);
    assertClose(uvArray[lastRow + 1], 0.5);
});

test('invalid crops fail instead of guessing projection dimensions', () => {
    assert.throws(() => cylindricalPanorama.getGeometryParameters({
        ...exampleMetadata,
        cropped_y: 6000
    }), /Invalid cylindrical panorama crop metadata/);
});

test('viewer restores its original equirectangular limits after cylindrical input', () => {
    const viewer = {
        config: {
            min_fov: 5,
            max_fov: 120,
            latitude_range: null,
            longitude_range: null
        },
        prop: { zoom_lvl: 50 },
        zoom() {}
    };

    cylindricalPanorama.configureViewer(viewer, exampleMetadata);
    assert.ok(Math.abs(viewer.config.max_fov - 180 * 2000 / 6990) < 1e-12);
    assert.equal(viewer.config.latitude_range.length, 2);

    cylindricalPanorama.configureViewer(viewer, { projection: 'equirectangular' });
    assert.equal(viewer.config.min_fov, 5);
    assert.equal(viewer.config.max_fov, 120);
    assert.equal(viewer.config.latitude_range, null);
});
