(function(root) {
    'use strict';

    var TWO_PI = Math.PI * 2;
    var HALF_PI = Math.PI / 2;
    var RADIUS = 100;
    var SEGMENTS = 128;

    function isCylindrical(panoData) {
        return !!panoData && panoData.projection === 'cylindrical';
    }

    function getGeometryParameters(panoData, radius) {
        var fullWidth = Number(panoData.full_width);
        var fullHeight = Number(panoData.full_height);
        var croppedWidth = Number(panoData.cropped_width);
        var croppedHeight = Number(panoData.cropped_height);
        var croppedX = Number(panoData.cropped_x);
        var croppedY = Number(panoData.cropped_y);

        if (![fullWidth, fullHeight, croppedWidth, croppedHeight, croppedX, croppedY]
                .every(function(value) { return isFinite(value); }) ||
                fullWidth <= 0 || fullHeight <= 0 ||
                croppedWidth <= 0 || croppedHeight <= 0 ||
                croppedX < 0 || croppedY < 0 ||
                croppedX + croppedWidth > fullWidth ||
                croppedY + croppedHeight > fullHeight) {
            throw new Error('Invalid cylindrical panorama crop metadata');
        }

        var verticalFov = Math.PI * croppedHeight / fullHeight;
        var centerLatitude = HALF_PI -
            Math.PI * (croppedY + croppedHeight / 2) / fullHeight;
        var topLatitude = centerLatitude + verticalFov / 2;
        var bottomLatitude = centerLatitude - verticalFov / 2;
        var cylinderRadius = radius || RADIUS;

        if (topLatitude >= HALF_PI || bottomLatitude <= -HALF_PI) {
            throw new Error('Cylindrical panorama crop reaches a pole');
        }

        var leftLongitude = TWO_PI * croppedX / fullWidth - Math.PI;
        var longitudeLength = TWO_PI * croppedWidth / fullWidth;

        return {
            radius: cylinderRadius,
            height: 2 * cylinderRadius * Math.tan(verticalFov / 2),
            centerY: cylinderRadius * Math.tan(centerLatitude),
            thetaStart: leftLongitude,
            thetaLength: longitudeLength,
            verticalFov: verticalFov,
            latitudeRange: [bottomLatitude, topLatitude],
            longitudeRange: croppedWidth === fullWidth ? null : [
                leftLongitude,
                leftLongitude + longitudeLength
            ],
            uMin: croppedX / fullWidth,
            uMax: (croppedX + croppedWidth) / fullWidth,
            vMin: 1 - (croppedY + croppedHeight) / fullHeight,
            vMax: 1 - croppedY / fullHeight
        };
    }

    function createGeometry(THREE, panoData) {
        var params = getGeometryParameters(panoData);
        var geometry = new THREE.CylinderBufferGeometry(
            params.radius,
            params.radius,
            params.height,
            SEGMENTS,
            1,
            true,
            params.thetaStart,
            params.thetaLength
        );
        var uvAttribute = geometry.attributes.uv;
        var uvArray = uvAttribute.array;

        for (var i = 0; i < uvArray.length; i += 2) {
            var u = uvArray[i];
            var v = uvArray[i + 1];
            uvArray[i] = params.uMin + u * (params.uMax - params.uMin);
            uvArray[i + 1] = params.vMin + v * (params.vMax - params.vMin);
        }

        uvAttribute.needsUpdate = true;
        geometry.panoramaCenterY = params.centerY;
        return geometry;
    }

    function disposeCustomGeometry(viewer) {
        if (viewer._cylindricalPanoramaGeometry) {
            viewer._cylindricalPanoramaGeometry.dispose();
            viewer._cylindricalPanoramaGeometry = null;
        }
    }

    function applyGeometry(viewer, panoData) {
        if (!viewer.mesh || !viewer._defaultPanoramaGeometry) {
            return;
        }

        if (isCylindrical(panoData)) {
            var geometry = createGeometry(root.THREE, panoData);
            disposeCustomGeometry(viewer);
            viewer._cylindricalPanoramaGeometry = geometry;
            viewer.mesh.geometry = geometry;
            viewer.mesh.position.y = geometry.panoramaCenterY;
        }
        else {
            disposeCustomGeometry(viewer);
            viewer.mesh.geometry = viewer._defaultPanoramaGeometry;
            viewer.mesh.position.y = 0;
        }
    }

    function install(PhotoSphereViewer) {
        var prototype = PhotoSphereViewer.prototype;
        if (prototype._cylindricalPanoramaInstalled) {
            return;
        }

        var createScene = prototype._createScene;
        prototype._createScene = function() {
            createScene.call(this);
            this._defaultPanoramaGeometry = this.mesh.geometry;
            applyGeometry(this, this.config.pano_data);
        };

        var setTexture = prototype._setTexture;
        prototype._setTexture = function(texture) {
            if (this.scene) {
                applyGeometry(this, this.config.pano_data);
            }
            return setTexture.call(this, texture);
        };

        prototype._cylindricalPanoramaInstalled = true;
    }

    function configureViewer(viewer, panoData) {
        if (!viewer._panoramaBaseConfig) {
            viewer._panoramaBaseConfig = {
                minFov: viewer.config.min_fov,
                maxFov: viewer.config.max_fov,
                latitudeRange: viewer.config.latitude_range,
                longitudeRange: viewer.config.longitude_range
            };
        }

        var base = viewer._panoramaBaseConfig;
        if (isCylindrical(panoData)) {
            var params = getGeometryParameters(panoData);
            var verticalFov = params.verticalFov * 180 / Math.PI;
            viewer.config.max_fov = Math.min(base.maxFov, verticalFov);
            viewer.config.min_fov = Math.min(base.minFov, viewer.config.max_fov / 2);
            viewer.config.latitude_range = params.latitudeRange;
            viewer.config.longitude_range = params.longitudeRange;
        }
        else {
            viewer.config.min_fov = base.minFov;
            viewer.config.max_fov = base.maxFov;
            viewer.config.latitude_range = base.latitudeRange;
            viewer.config.longitude_range = base.longitudeRange;
        }

        viewer.zoom(viewer.prop.zoom_lvl, false);
    }

    var api = {
        isCylindrical: isCylindrical,
        getGeometryParameters: getGeometryParameters,
        createGeometry: createGeometry,
        configureViewer: configureViewer,
        install: install
    };

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
    else {
        root.CylindricalPanorama = api;
    }
}(typeof window !== 'undefined' ? window : this));
