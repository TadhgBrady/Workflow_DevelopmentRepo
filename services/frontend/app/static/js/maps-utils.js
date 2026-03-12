/**
 * Google Maps utility functions for the Workflow Platform.
 *
 * Loaded only on pages that need maps via the {% block head_maps %} block.
 * All functions check window.mapsReady and gracefully degrade (no-op +
 * console.debug) if the Google Maps JS API has not loaded.
 *
 * @file maps-utils.js
 */

/* global google */

// ──────────────────────────────────────────────────────────────────────────────
// API readiness
// ──────────────────────────────────────────────────────────────────────────────

/** @type {boolean} */
window.mapsReady = false;

/**
 * Global callback invoked by the Google Maps JS API `callback` parameter.
 * Sets the readiness flag and dispatches a custom DOM event so Alpine.js
 * components (or any listener) can react.
 *
 * @returns {void}
 */
function initMapsReady() {
    window.mapsReady = true;
    document.dispatchEvent(new CustomEvent("mapsReady"));
}

// ──────────────────────────────────────────────────────────────────────────────
// Address Autocomplete
// ──────────────────────────────────────────────────────────────────────────────

/**
 * Attach Google Places Autocomplete to a text input.
 *
 * On `place_changed` the function extracts lat/lng, formatted address, and
 * Eircode (postal_code) from `address_components`, then populates the
 * corresponding hidden fields and optionally renders a map preview.
 *
 * @param {string} inputId - DOM id of the address `<input>`.
 * @param {Object} [options={}] - Configuration options.
 * @param {string} [options.latField] - DOM id of the hidden latitude input.
 * @param {string} [options.lngField] - DOM id of the hidden longitude input.
 * @param {string} [options.eircodeField] - DOM id of the eircode input.
 * @param {string} [options.mapPreview] - DOM id of a container for a map preview.
 * @returns {google.maps.places.Autocomplete|null} The Autocomplete instance, or null.
 */
function initAddressAutocomplete(inputId, options) {
    if (!window.mapsReady) {
        console.debug("[maps-utils] API not ready — skipping autocomplete for", inputId);
        return null;
    }

    const input = document.getElementById(inputId);
    if (!input) {
        console.debug("[maps-utils] Input not found:", inputId);
        return null;
    }

    const opts = options || {};

    const autocomplete = new google.maps.places.Autocomplete(input, {
        componentRestrictions: { country: "ie" },
        fields: ["address_components", "formatted_address", "geometry"],
    });

    autocomplete.addListener("place_changed", function () {
        const place = autocomplete.getPlace();
        if (!place.geometry) return;

        const lat = place.geometry.location.lat();
        const lng = place.geometry.location.lng();

        // Populate hidden lat/lng fields
        if (opts.latField) {
            const el = document.getElementById(opts.latField);
            if (el) el.value = lat;
        }
        if (opts.lngField) {
            const el = document.getElementById(opts.lngField);
            if (el) el.value = lng;
        }

        // Extract Eircode from address_components
        if (opts.eircodeField && place.address_components) {
            const postal = place.address_components.find(function (c) {
                return c.types.includes("postal_code");
            });
            if (postal) {
                const el = document.getElementById(opts.eircodeField);
                if (el) el.value = postal.long_name;
            }
        }

        // Update the address input with formatted address
        input.value = place.formatted_address || input.value;

        // Show map preview if container specified
        if (opts.mapPreview) {
            renderStaticMap(opts.mapPreview, lat, lng);
        }
    });

    return autocomplete;
}

// ──────────────────────────────────────────────────────────────────────────────
// Eircode Resolver
// ──────────────────────────────────────────────────────────────────────────────

/**
 * Resolve an Eircode to an address + lat/lng on blur or Enter key.
 *
 * Uses the Google Maps Geocoder to look up the Eircode value and populate
 * the associated address and coordinate fields.
 *
 * @param {string} eircodeInputId - DOM id of the Eircode input.
 * @param {string} addressInputId - DOM id of the address input to populate.
 * @param {string} latId - DOM id of the hidden latitude input.
 * @param {string} lngId - DOM id of the hidden longitude input.
 * @returns {void}
 */
function initEircodeResolver(eircodeInputId, addressInputId, latId, lngId) {
    if (!window.mapsReady) {
        console.debug("[maps-utils] API not ready — skipping eircode resolver");
        return;
    }

    const eircodeInput = document.getElementById(eircodeInputId);
    if (!eircodeInput) return;

    /** @param {Event} _event */
    function resolve(_event) {
        const eircode = eircodeInput.value.trim();
        if (!eircode) return;

        geocodeAddress(eircode + ", Ireland").then(function (result) {
            if (!result) return;

            const addrEl = document.getElementById(addressInputId);
            if (addrEl) addrEl.value = result.formatted_address;

            const latEl = document.getElementById(latId);
            if (latEl) latEl.value = result.lat;

            const lngEl = document.getElementById(lngId);
            if (lngEl) lngEl.value = result.lng;
        });
    }

    eircodeInput.addEventListener("blur", resolve);
    eircodeInput.addEventListener("keydown", function (e) {
        if (e.key === "Enter") {
            e.preventDefault();
            resolve(e);
        }
    });
}

// ──────────────────────────────────────────────────────────────────────────────
// Static Map Rendering
// ──────────────────────────────────────────────────────────────────────────────

/**
 * Render a Google Map with a single marker inside a container element.
 *
 * @param {string} containerId - DOM id of the map container.
 * @param {number} lat - Latitude.
 * @param {number} lng - Longitude.
 * @param {Object} [options={}] - Optional map settings.
 * @param {number} [options.zoom=15] - Zoom level.
 * @returns {google.maps.Map|null} The Map instance, or null.
 */
function renderStaticMap(containerId, lat, lng, options) {
    if (!window.mapsReady) {
        console.debug("[maps-utils] API not ready — skipping map render");
        return null;
    }

    const container = document.getElementById(containerId);
    if (!container) return null;

    const opts = options || {};
    const position = { lat: Number(lat), lng: Number(lng) };

    container.style.display = "block";

    /** @type {google.maps.MapOptions} */
    const mapOpts = {
        center: position,
        zoom: opts.zoom || 15,
        disableDefaultUI: true,
        zoomControl: true,
    };
    // Inherit the configured Map ID if available
    const mapCanvas = document.getElementById("map-canvas");
    const mapId = (mapCanvas && mapCanvas.dataset.mapId) || "";
    if (mapId) mapOpts.mapId = mapId;

    const map = new google.maps.Map(container, mapOpts);

    new google.maps.marker.AdvancedMarkerElement({ position: position, map: map });

    return map;
}

// ──────────────────────────────────────────────────────────────────────────────
// Directions Rendering
// ──────────────────────────────────────────────────────────────────────────────

/**
 * Render driving directions between two points inside a container.
 *
 * @param {string} containerId - DOM id of the directions container.
 * @param {{ lat: number, lng: number }|string} origin - Start point.
 * @param {{ lat: number, lng: number }|string} destination - End point.
 * @returns {void}
 */
function renderDirections(containerId, origin, destination) {
    if (!window.mapsReady) {
        console.debug("[maps-utils] API not ready — skipping directions render");
        return;
    }

    const container = document.getElementById(containerId);
    if (!container) return;

    container.style.display = "block";

    /** @type {google.maps.MapOptions} */
    const dirMapOpts = {
        center: { lat: 53.35, lng: -6.26 },
        zoom: 8,
        disableDefaultUI: true,
        zoomControl: true,
    };
    const mapCanvas = document.getElementById("map-canvas");
    const dirMapId = (mapCanvas && mapCanvas.dataset.mapId) || "";
    if (dirMapId) dirMapOpts.mapId = dirMapId;

    const map = new google.maps.Map(container, dirMapOpts);

    const directionsService = new google.maps.DirectionsService();
    directionsService.route(
        {
            origin: origin,
            destination: destination,
            travelMode: google.maps.TravelMode.DRIVING,
        },
        function (result, status) {
            if (status === google.maps.DirectionsStatus.OK) {
                new google.maps.Polyline({
                    path: result.routes[0].overview_path,
                    strokeColor: "#0d9488",
                    strokeWeight: 4,
                    strokeOpacity: 0.8,
                    map: map,
                });
            } else {
                console.debug("[maps-utils] Directions request failed:", status);
            }
        }
    );
}

// ──────────────────────────────────────────────────────────────────────────────
// Client-side Geocoding
// ──────────────────────────────────────────────────────────────────────────────

/**
 * Promise-based client-side geocoding using google.maps.Geocoder.
 *
 * @param {string} address - The address or Eircode string to geocode.
 * @returns {Promise<{lat: number, lng: number, formatted_address: string}|null>}
 *     Resolved location or null if geocoding fails.
 */
function geocodeAddress(address) {
    if (!window.mapsReady) {
        console.debug("[maps-utils] API not ready — skipping geocode");
        return Promise.resolve(null);
    }

    const geocoder = new google.maps.Geocoder();

    return new Promise(function (resolve) {
        geocoder.geocode({ address: address }, function (results, status) {
            if (status === google.maps.GeocoderStatus.OK && results.length > 0) {
                resolve({
                    lat: results[0].geometry.location.lat(),
                    lng: results[0].geometry.location.lng(),
                    formatted_address: results[0].formatted_address,
                });
            } else {
                console.debug("[maps-utils] Geocode failed:", status);
                resolve(null);
            }
        });
    });
}
