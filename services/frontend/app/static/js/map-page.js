/**
 * Map View page — Alpine.js component.
 *
 * Loads scheduled jobs from the calendar API, plots them as colour-coded
 * markers on a Google Map, and provides filter controls + route planning.
 *
 * @file map-page.js
 */

/* global google, markerClusterer, authFetch */

// ── Status → marker colour mapping ──────────────────────────────────────────

/** @type {Record<string, string>} */
const STATUS_COLOURS = {
    scheduled: "#0d9488",   // teal-600
    in_progress: "#2563eb", // blue-600
    completed: "#16a34a",   // green-600
    pending: "#d97706",     // amber-600
    cancelled: "#dc2626",   // red-600
};

/**
 * Alpine.js component for the Map View page.
 *
 * @returns {Object} Alpine data object.
 */
function mapViewApp() {
    /** @type {Date} */
    const today = new Date();
    const yyyy = today.getFullYear();
    const mm = String(today.getMonth() + 1).padStart(2, "0");

    // Default range: current month
    const monthStart = `${yyyy}-${mm}-01`;
    const lastDay = new Date(yyyy, today.getMonth() + 1, 0).getDate();
    const monthEnd = `${yyyy}-${mm}-${String(lastDay).padStart(2, "0")}`;

    return {
        // ── State ────────────────────────────────────────────────
        /** @type {google.maps.Map|null} */
        map: null,
        /** @type {Array<Object>} */
        allJobs: [],
        /** @type {Array<Object>} */
        visibleJobs: [],
        /** @type {Array<Object>} */
        employees: [],
        /** @type {Array<google.maps.marker.AdvancedMarkerElement>} */
        markers: [],
        /** @type {Object|null} */
        clusterer: null,
        /** @type {google.maps.InfoWindow|null} */
        infoWindow: null,

        // Filters
        startDate: monthStart,
        endDate: monthEnd,
        filterStatus: "",
        filterEmployee: "",
        loading: false,

        // Route planning
        routeMode: false,
        /** @type {Array<Object>} */
        routeStops: [],
        /** @type {Object|null} */
        routeInfo: null,
        /** @type {google.maps.Polyline|null} */
        routePolyline: null,

        // ── Lifecycle ────────────────────────────────────────────

        /**
         * Initialise the map and load data.
         * Waits for the Maps API to be ready before rendering.
         *
         * @returns {void}
         */
        init() {
            if (window.mapsReady) {
                this._setup();
            } else {
                document.addEventListener("mapsReady", () => this._setup(), { once: true });
            }
        },

        /**
         * Internal setup — called once the Maps JS API is ready.
         *
         * @returns {void}
         */
        _setup() {
            const canvas = document.getElementById("map-canvas");
            const mapId = canvas ? canvas.dataset.mapId : "";

            /** @type {google.maps.MapOptions} */
            const mapOpts = {
                center: { lat: 53.35, lng: -6.26 },
                zoom: 8,
                mapTypeControl: true,
                streetViewControl: false,
                fullscreenControl: true,
            };
            if (mapId) mapOpts.mapId = mapId;

            this.map = new google.maps.Map(canvas, mapOpts);

            this.infoWindow = new google.maps.InfoWindow();

            // Load employees and jobs in parallel
            Promise.all([this.loadEmployees(), this.loadJobs()]);
        },

        // ── Data loading ─────────────────────────────────────────

        /**
         * Fetch employees for the filter dropdown.
         *
         * @returns {Promise<void>}
         */
        async loadEmployees() {
            try {
                const resp = await authFetch("/api/employees/");
                if (resp.ok) {
                    const data = await resp.json();
                    this.employees = Array.isArray(data) ? data : (data.items || []);
                }
            } catch (err) {
                console.debug("Map: failed to load employees", err);
            }
        },

        /**
         * Fetch jobs for the selected date range and render markers.
         *
         * @returns {Promise<void>}
         */
        async loadJobs() {
            if (!this.startDate || !this.endDate) return;
            this.loading = true;

            try {
                const url = `/api/jobs/calendar?start_date=${this.startDate}&end_date=${this.endDate}`;
                const resp = await authFetch(url);

                if (!resp.ok) {
                    console.error("Map: calendar API returned", resp.status);
                    this.allJobs = [];
                } else {
                    const data = await resp.json();
                    // Calendar API returns day-grouped data:
                    // [{date, jobs: [...], total_jobs}, ...]
                    // Flatten into a single job list for the map.
                    const dayGroups = Array.isArray(data) ? data : (data.events || []);
                    const jobMap = new Map();
                    dayGroups.forEach((day) => {
                        (day.jobs || []).forEach((j) => jobMap.set(j.id, j));
                    });
                    this.allJobs = Array.from(jobMap.values());
                }
            } catch (err) {
                console.error("Map: failed to load jobs", err);
                this.allJobs = [];
            }

            this.applyFilters();
            this.loading = false;
        },

        // ── Filtering ────────────────────────────────────────────

        /**
         * Apply status/employee filters and re-render markers.
         *
         * @returns {void}
         */
        applyFilters() {
            let jobs = this.allJobs.filter(
                (j) => j.latitude != null && j.longitude != null
            );

            if (this.filterStatus) {
                jobs = jobs.filter((j) => j.status === this.filterStatus);
            }
            if (this.filterEmployee) {
                const empId = parseInt(this.filterEmployee, 10);
                jobs = jobs.filter((j) => j.assigned_to === empId || j.assigned_employee_id === empId);
            }

            this.visibleJobs = jobs;
            this._renderMarkers();
        },

        // ── Marker rendering ─────────────────────────────────────

        /**
         * Clear existing markers and render new ones for visibleJobs.
         *
         * @returns {void}
         */
        _renderMarkers() {
            // Clean up previous markers
            this.markers.forEach((m) => { m.map = null; });
            this.markers = [];
            if (this.clusterer) {
                this.clusterer.clearMarkers();
            }

            if (!this.map) return;

            const bounds = new google.maps.LatLngBounds();
            let hasMarkers = false;

            this.visibleJobs.forEach((job) => {
                const lat = parseFloat(job.latitude);
                const lng = parseFloat(job.longitude);
                if (isNaN(lat) || isNaN(lng)) return;

                const pos = { lat, lng };
                const colour = STATUS_COLOURS[job.status] || "#6b7280";

                const pin = new google.maps.marker.PinElement({
                    background: colour,
                    borderColor: colour,
                    glyphColor: "#FFFFFF",
                    scale: 1.1,
                });

                const marker = new google.maps.marker.AdvancedMarkerElement({
                    position: pos,
                    map: this.map,
                    title: job.title,
                    content: pin,
                });

                marker.addEventListener("gmp-click", () => {
                    if (this.routeMode) {
                        this._toggleRouteStop(job);
                        return;
                    }
                    this._showInfoWindow(marker, job);
                });

                this.markers.push(marker);
                bounds.extend(pos);
                hasMarkers = true;
            });

            // Set up clustering with custom AdvancedMarkerElement renderer
            if (typeof markerClusterer !== "undefined" && markerClusterer.MarkerClusterer) {
                this.clusterer = new markerClusterer.MarkerClusterer({
                    map: this.map,
                    markers: this.markers,
                    renderer: {
                        /**
                         * Custom cluster renderer using AdvancedMarkerElement
                         * to avoid legacy google.maps.Marker deprecation.
                         *
                         * @param {{ count: number, position: google.maps.LatLng }} cluster
                         * @param {object} _stats
                         * @param {google.maps.Map} map
                         * @returns {google.maps.marker.AdvancedMarkerElement}
                         */
                        render({ count, position }, _stats, map) {
                            const size = count < 10 ? 34 : count < 50 ? 40 : 48;
                            const el = document.createElement("div");
                            el.textContent = String(count);
                            el.style.cssText =
                                `display:flex;align-items:center;justify-content:center;` +
                                `width:${size}px;height:${size}px;border-radius:50%;` +
                                `background:#0d9488;color:#fff;font-weight:700;font-size:13px;` +
                                `box-shadow:0 2px 6px rgba(0,0,0,.3);border:2px solid #fff;cursor:pointer;`;
                            return new google.maps.marker.AdvancedMarkerElement({
                                position,
                                content: el,
                                map,
                            });
                        },
                    },
                });
            }

            // Fit bounds if we have markers
            if (hasMarkers) {
                this.map.fitBounds(bounds);
                // Don't zoom in too far for a single marker
                const listener = google.maps.event.addListener(this.map, "idle", () => {
                    if (this.map.getZoom() > 15) this.map.setZoom(15);
                    google.maps.event.removeListener(listener);
                });
            }
        },

        /**
         * Show an info window for a job marker.
         *
         * @param {google.maps.marker.AdvancedMarkerElement} marker - The clicked marker.
         * @param {Object} job - The job data object.
         * @returns {void}
         */
        _showInfoWindow(marker, job) {
            const statusBadge = `<span style="display:inline-block;padding:1px 6px;border-radius:9999px;font-size:11px;font-weight:600;background:${STATUS_COLOURS[job.status] || "#6b7280"}20;color:${STATUS_COLOURS[job.status] || "#6b7280"}">${(job.status || "").replace("_", " ")}</span>`;

            const time = job.scheduled_start
                ? new Date(job.scheduled_start).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })
                : "Unscheduled";

            const customer = job.customer_name || "";
            const address = job.address || job.location || "";

            const directionsUrl = `https://www.google.com/maps/dir/?api=1&destination=${job.latitude},${job.longitude}`;

            const content = `
                <div style="max-width:260px;font-family:system-ui,sans-serif;">
                    <p style="margin:0 0 4px;font-size:14px;font-weight:600;color:#1f2937;">${this._escapeHtml(job.title || "Untitled Job")}</p>
                    <p style="margin:0 0 6px;">${statusBadge}</p>
                    ${customer ? `<p style="margin:0 0 2px;font-size:12px;color:#6b7280;">Customer: ${this._escapeHtml(customer)}</p>` : ""}
                    <p style="margin:0 0 2px;font-size:12px;color:#6b7280;">${this._escapeHtml(time)}</p>
                    ${address ? `<p style="margin:0 0 6px;font-size:12px;color:#6b7280;">${this._escapeHtml(address)}</p>` : ""}
                    <div style="display:flex;gap:8px;margin-top:6px;">
                        <a href="${directionsUrl}" target="_blank" rel="noopener noreferrer"
                           style="font-size:12px;color:#0d9488;text-decoration:none;font-weight:500;">Get Directions ↗</a>
                        <a href="/calendar" style="font-size:12px;color:#2563eb;text-decoration:none;font-weight:500;">View in Calendar ↗</a>
                    </div>
                </div>
            `;

            this.infoWindow.setContent(content);
            this.infoWindow.open({ anchor: marker, map: this.map });
        },

        // ── Route planning ───────────────────────────────────────

        /**
         * Toggle route planning mode on/off.
         *
         * @returns {void}
         */
        toggleRouteMode() {
            this.routeMode = !this.routeMode;
            if (!this.routeMode) {
                this.clearRoute();
            }
        },

        /**
         * Add or remove a job from the route stops list.
         *
         * @param {Object} job - The job to toggle.
         * @returns {void}
         */
        _toggleRouteStop(job) {
            const idx = this.routeStops.findIndex((s) => s.id === job.id);
            if (idx >= 0) {
                this.routeStops.splice(idx, 1);
            } else {
                this.routeStops.push({
                    id: job.id,
                    title: job.title,
                    address: job.address || job.location || "",
                    lat: parseFloat(job.latitude),
                    lng: parseFloat(job.longitude),
                });
            }
        },

        /**
         * Remove a stop by index.
         *
         * @param {number} idx - The index of the stop to remove.
         * @returns {void}
         */
        removeStop(idx) {
            this.routeStops.splice(idx, 1);
            // Re-calculate if we already have a route displayed
            if (this.routeInfo && this.routeStops.length >= 2) {
                this.calculateRoute();
            } else {
                this.routeInfo = null;
                this._clearRoutePolyline();
            }
        },

        /**
         * Calculate and display a route between the selected stops.
         *
         * @returns {void}
         */
        calculateRoute() {
            if (this.routeStops.length < 2) return;

            const origin = { lat: this.routeStops[0].lat, lng: this.routeStops[0].lng };
            const dest = {
                lat: this.routeStops[this.routeStops.length - 1].lat,
                lng: this.routeStops[this.routeStops.length - 1].lng,
            };

            const waypoints = this.routeStops.slice(1, -1).map((s) => ({
                location: { lat: s.lat, lng: s.lng },
                stopover: true,
            }));

            const svc = new google.maps.DirectionsService();
            svc.route(
                {
                    origin,
                    destination: dest,
                    waypoints,
                    travelMode: google.maps.TravelMode.DRIVING,
                },
                (result, status) => {
                    if (status === "OK") {
                        this._renderRoutePolyline(result);
                        this._summariseRoute(result);
                    } else {
                        console.error("Directions request failed:", status);
                    }
                }
            );
        },

        /**
         * Re-calculate the route with waypoint optimisation enabled.
         *
         * @returns {void}
         */
        optimizeRoute() {
            if (this.routeStops.length < 3) return;

            const origin = { lat: this.routeStops[0].lat, lng: this.routeStops[0].lng };
            const dest = {
                lat: this.routeStops[this.routeStops.length - 1].lat,
                lng: this.routeStops[this.routeStops.length - 1].lng,
            };

            const waypoints = this.routeStops.slice(1, -1).map((s) => ({
                location: { lat: s.lat, lng: s.lng },
                stopover: true,
            }));

            const svc = new google.maps.DirectionsService();
            svc.route(
                {
                    origin,
                    destination: dest,
                    waypoints,
                    optimizeWaypoints: true,
                    travelMode: google.maps.TravelMode.DRIVING,
                },
                (result, status) => {
                    if (status === "OK") {
                        // Reorder stops based on optimised order
                        const order = result.routes[0].waypoint_order;
                        const middleStops = this.routeStops.slice(1, -1);
                        const reordered = order.map((i) => middleStops[i]);
                        this.routeStops = [
                            this.routeStops[0],
                            ...reordered,
                            this.routeStops[this.routeStops.length - 1],
                        ];

                        this._renderRoutePolyline(result);
                        this._summariseRoute(result);
                    } else {
                        console.error("Optimised directions request failed:", status);
                    }
                }
            );
        },

        /**
         * Extract total distance and duration from a directions result.
         *
         * @param {google.maps.DirectionsResult} result - The directions response.
         * @returns {void}
         */
        _summariseRoute(result) {
            const legs = result.routes[0].legs;
            let totalDist = 0;
            let totalSec = 0;
            legs.forEach((leg) => {
                totalDist += leg.distance.value;
                totalSec += leg.duration.value;
            });

            const km = (totalDist / 1000).toFixed(1);
            const hrs = Math.floor(totalSec / 3600);
            const mins = Math.round((totalSec % 3600) / 60);

            this.routeInfo = {
                distance: `${km} km`,
                duration: hrs > 0 ? `${hrs}h ${mins}m` : `${mins} min`,
            };
        },

        /**
         * Clear the route and all stops.
         *
         * @returns {void}
         */
        clearRoute() {
            this.routeStops = [];
            this.routeInfo = null;
            this._clearRoutePolyline();
        },

        /**
         * Render the route as a polyline on the map.
         *
         * @param {google.maps.DirectionsResult} result - The directions response.
         * @returns {void}
         */
        _renderRoutePolyline(result) {
            this._clearRoutePolyline();
            const path = result.routes[0].overview_path;
            this.routePolyline = new google.maps.Polyline({
                path: path,
                strokeColor: "#0d9488",
                strokeWeight: 4,
                strokeOpacity: 0.8,
                map: this.map,
            });
        },

        /**
         * Remove the route polyline from the map.
         *
         * @returns {void}
         */
        _clearRoutePolyline() {
            if (this.routePolyline) {
                this.routePolyline.setMap(null);
                this.routePolyline = null;
            }
        },

        // ── Helpers ──────────────────────────────────────────────

        /**
         * Escape HTML entities to prevent XSS in info window content.
         *
         * @param {string} str - Raw string.
         * @returns {string} Escaped string.
         */
        _escapeHtml(str) {
            const div = document.createElement("div");
            div.appendChild(document.createTextNode(str));
            return div.innerHTML;
        },
    };
}
