# Google Maps Implementation Plan

> **Status:** Planning — not yet implemented
> **Date:** March 11, 2026
> **Author:** Development Team
> **Codebase version:** Post-migration `0004` (add user permissions)

---

## TL;DR

Add Google Maps to the CRM platform for address autocomplete, map display, directions, Eircode↔address resolution, and a dedicated map view page. Follows the existing **layered microservice architecture** with a new **`maps-access-service`** (port 8009) that wraps the Google Maps API — the same pattern used by DB-access services wrapping PostgreSQL. Two API keys: browser key (HTTP referrer restricted) and server key (IP restricted). BL services call maps-access-service via httpx; frontend uses the Google Maps JavaScript API directly.

### Architecture Diagram

```
Frontend (8000)
  ├── Google Maps JS API (browser key, client-side autocomplete/map rendering)
  │   └── Loaded on-demand via Dynamic Library Import (only on pages that need maps)
  └── authFetch → BL Services
        ├── job-bl-service (8006) ──httpx──→ maps-access-service (8009) ──→ Google Geocoding API
        ├── customer-bl-service (8007) ──httpx──→ maps-access-service (8009) ──→ Google Geocoding API
        └── (existing DB-access calls unchanged)
```

### How maps-access-service Is Protected

maps-access-service follows the **exact same isolation pattern** as DB-access services (8001-8003):
- It sits on `crm_network` so BL services can reach it via Docker DNS
- It has **no NGINX upstream block** and **no NGINX location block** — NGINX has no route to it
- This makes it unreachable from outside the Docker network without any explicit deny rules
- This is the same proven pattern that protects user-db-access (8001), customer-db-access (8002), and job-db-access (8003)

---

## Phase 1: maps-access-service Scaffold

### Step 1.1 — Create service directory structure
- **New directory**: `services/maps-access-service/`
  ```
  services/maps-access-service/
  ├── Dockerfile
  ├── pytest.ini
  ├── requirements.txt
  └── app/
      ├── __init__.py
      ├── main.py              # FastAPI app, lifespan, health endpoint
      ├── api/
      │   ├── __init__.py
      │   └── routes.py        # /api/v1/maps/* endpoints
      ├── schemas/
      │   ├── __init__.py
      │   └── maps.py          # Request/response Pydantic schemas
      ├── services/
      │   ├── __init__.py
      │   └── google_maps.py   # Google Maps API adapter (httpx)
      └── tests/
          ├── __init__.py
          ├── conftest.py
          └── test_routes.py
  ```

### Step 1.2 — Service implementation
- **Port**: 8009
- **Endpoints**:
  | Route | Method | Purpose |
  |-------|--------|---------|
  | `/api/v1/maps/geocode` | POST | Address → lat/lng + formatted address + eircode |
  | `/api/v1/maps/reverse-geocode` | POST | lat/lng → address + eircode |
  | `/api/v1/maps/geocode-eircode` | POST | Eircode → lat/lng + address |
  | `/api/v1/health` | GET | Standard health check |
- **No auth** — access-layer service, unreachable from outside (no NGINX upstream — same as DB-access services)
- **No business logic** — pure API wrapper with input validation only
- **Adapter** (`app/services/google_maps.py`):
  - Uses `httpx.AsyncClient` with `settings.google_maps_server_key`
  - Ireland region bias (`region=ie`) for all geocoding calls
  - All calls wrapped in try/except — returns `None`/error response on failure
  - Redis DB5 cache for geocode results (avoids duplicate API calls, persists across deploys). Key pattern: `maps:geocode:{sha256(address)}`. Falls back to in-memory `functools.lru_cache` if Redis is unavailable — same resilience pattern as all other services. (DB0=auth, DB1=user-bl, DB2=job-bl, DB3=customer-bl, DB4=admin-bl — DB5 is the next available.)
  - If server key is empty, all endpoints return graceful "service unavailable" responses (HTTP 200 with `{ "available": false }`)

### Step 1.3 — Dockerfile
- Follow existing Dockerfile pattern (python:3.11-slim, `COPY shared`, non-root user)
- `CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8009"]`

---

## Phase 2: Configuration & Infrastructure

### Step 2.1 — Add Google Maps settings to shared config
- **File**: `services/shared/common/config.py`
- Add to `Settings` class (alongside existing service URLs like `job_bl_service_url`, `auth_service_url`, etc.):
  - `google_maps_browser_key: str = ""` — for frontend JS API (restricted by HTTP referrer)
  - `google_maps_server_key: str = ""` — for maps-access-service (restricted by IP)
  - `maps_service_url: str = "http://maps-access-service:8009"` — service URL for BL→maps calls

### Step 2.2 — Update environment configuration
- **File**: `.env.example` — add `GOOGLE_MAPS_BROWSER_KEY=` and `GOOGLE_MAPS_SERVER_KEY=`
- **File**: `docker-compose.yml`:
  - Add `maps-access-service` container definition:
    - `expose: ["8009"]` (NOT `ports` — same as DB-access services)
    - `depends_on: []` (stateless — no DB or migration-runner dependency)
    - Health check: `python -c "import urllib.request; urllib.request.urlopen('http://localhost:8009/api/v1/health')"` (matches existing pattern)
    - `networks: [crm_network]`
  - Pass `GOOGLE_MAPS_SERVER_KEY` to maps-access-service only
  - Pass `GOOGLE_MAPS_BROWSER_KEY` to frontend service only
  - Pass `MAPS_SERVICE_URL` to job-bl-service and customer-bl-service
  - Do **NOT** add maps-access-service to nginx `depends_on` — NGINX has no route to it

### Step 2.3 — Inject browser key into frontend templates
- **File**: `services/frontend/app/main.py` — add Jinja2 global:
  ```python
  templates.env.globals["google_maps_key"] = settings.google_maps_browser_key
  ```
- This avoids passing the key in every route handler

---

## Phase 3: Database Schema Changes

### Step 3.1 — New Alembic migration
- **File**: `services/shared/migrations/versions/20260311_0005_add_geocoordinates.py`
- **Revision**: `"0005"`, **down_revision**: `"0004"` (chains after `0004_add_user_permissions.py`)
- Add to `jobs` table:
  - `latitude DOUBLE PRECISION NULL`
  - `longitude DOUBLE PRECISION NULL`
- Add to `customers` table:
  - `latitude DOUBLE PRECISION NULL`
  - `longitude DOUBLE PRECISION NULL`
- Add composite index `ix_jobs_lat_lng` on `(latitude, longitude)` for spatial queries
- Add composite index `ix_customers_lat_lng` on `(latitude, longitude)`
- Follow existing migration pattern from `0003`: idempotent `DO $$` blocks, `op.add_column()`, `op.create_index()`, matching `downgrade()` with `op.drop_index()` and `op.drop_column()`

### Step 3.2 — Update ORM models
- **File**: `services/job-db-access-service/app/models/job.py` — add `latitude: Mapped[float | None]` and `longitude: Mapped[float | None]` columns using `mapped_column(Float, nullable=True)`
- **File**: `services/customer-db-access-service/app/models/customer.py` — same two columns

### Step 3.3 — Update DB-access schemas
- **File**: `services/job-db-access-service/app/schemas/job.py`:
  - Add `latitude: float | None = None` and `longitude: float | None = None` to `JobCreate`, `JobUpdate`, `JobResponse`
  - Add `latitude: float | None = None` and `longitude: float | None = None` to `CalendarEventResponse` (needed by the map page — Phase 9 reuses the calendar endpoint)
  - Add `location: str | None = None` to `CalendarEventResponse` (info windows need the address text; note: the DB column is `location`, which BL services translate to `address`)
- **File**: `services/customer-db-access-service/app/schemas/` — add same lat/lng fields to customer schemas

---

## Phase 4: BL Service Integration

### Step 4.1 — Wire job-bl-service to maps-access-service *(depends on Phase 1 + 3)*
- **File**: `services/job-bl-service/app/service_client.py`
  - Add `_maps_client = httpx.AsyncClient(base_url=settings.maps_service_url, timeout=10.0)` (same pattern as existing `_http_client` and `_job_db_client`)
  - In `create_job()` and `update_job()`: if address/eircode is provided but lat/lng are missing, call `POST maps-access-service:8009/api/v1/maps/geocode` to populate them before forwarding to DB-access service
  - Geocoding failure is non-blocking — job is created/updated without coordinates (graceful degradation). Wrap in try/except like Redis calls — log at DEBUG, never block the write.
  - `latitude`/`longitude` need no field translation — same name in BL and DB layers (unlike `assigned_to` ↔ `assigned_employee_id`). They pass through `_to_db_payload()` and `_from_db_response()` unchanged.
- **File**: `services/job-bl-service/app/schemas.py`:
  - Add `latitude: float | None = None` and `longitude: float | None = None` to job request/response schemas
  - Add `latitude: float | None = None`, `longitude: float | None = None`, and `address: str | None = None` to `CalendarJobResponse` (this schema currently has `id`, `title`, `start_time`, `end_time`, `all_day`, `status`, `priority`, `color`, `assigned_to`, `customer_id` — coordinates + address are needed by Phase 9's map page which reuses the calendar endpoint)

### Step 4.2 — Wire customer-bl-service to maps-access-service
- **File**: `services/customer-bl-service/app/service_client.py` — same geocoding pattern as job-bl
- **File**: `services/customer-bl-service/app/schemas.py` — add lat/lng fields to customer request/response schemas

---

## Phase 5: NGINX & Security Updates

### Step 5.1 — Update Permissions-Policy *(parallel with Phase 2-4)*
- **File**: `services/nginx/nginx.conf` (line ~184)
- Change `geolocation=()` to `geolocation=(self)` to allow optional browser geolocation ("locate me" button)
- **File**: `services/nginx/nginx-ci.conf` (line ~145) — same change

### Step 5.2 — Add Content-Security-Policy for Google Maps domains
- **File**: `services/nginx/nginx.conf`
- Add CSP header allowing Google Maps resources:
  ```
  Content-Security-Policy "
    default-src 'self';
    script-src 'self' 'unsafe-inline' 'unsafe-eval' https://maps.googleapis.com https://unpkg.com https://cdn.tailwindcss.com https://cdn.jsdelivr.net;
    connect-src 'self' https://maps.googleapis.com;
    img-src 'self' data: https://maps.googleapis.com https://maps.gstatic.com https://*.ggpht.com;
    style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net;
    font-src 'self' https://fonts.gstatic.com;
    frame-src https://www.google.com https://maps.google.com;
  ";
  ```
- **Note on `unsafe-eval`**: This is a known requirement of the Google Maps JS API — it uses `eval()` internally for dynamic code loading. Since the project currently has NO CSP header at all, adding one with `unsafe-eval` is a net security improvement. Document this trade-off in a code comment in nginx.conf so future security audits don't flag it as an oversight.
- **File**: `services/nginx/nginx-ci.conf` — add the same CSP header

### Step 5.3 — No NGINX upstream needed for maps-access-service
- maps-access-service is an **access-layer** service (like DB-access services on ports 8001-8003)
- Existing DB-access services have **zero** NGINX upstream blocks and **zero** location blocks — they are unreachable from outside simply because NGINX has no route to them
- maps-access-service follows the exact same pattern: it's on `crm_network` for BL service access, but NGINX never routes to it
- Do **NOT** add an upstream block — this would create an unnecessary attack surface

---

## Phase 6: Frontend — Shared Maps Utility

### Step 6.1 — Load Google Maps JavaScript API (on-demand)
- **Do NOT** load the Maps API globally in `base.html` `<head>` — it adds ~200KB of JS to every page (login, customer list, etc.) when only a few pages need it
- Instead, add a **new Jinja2 block** inside the existing `{% block head %}` in `base.html` for per-page opt-in (note: `base.html` currently only has `{% block head %}`, `{% block content %}`, and no `head_maps` block — this must be created):
  ```html
  {# base.html — inside <head>, after Tailwind/Alpine/HTMX, before closing </head> #}
  {% block head_maps %}{% endblock %}
  ```
  ```html
  {# pages that need maps (job_modal, customer_modal, map.html, calendar.html) #}
  {% block head_maps %}
  {% if google_maps_key %}
  <script>
    (g=>{var h,a,k,p="The Google Maps JavaScript API",c="google",l="importLibrary",q="__aw",d="__gm",e=0,f=0,m;
    /* Google's Dynamic Library Import bootstrap — loads API on first use */
    /* See: https://developers.google.com/maps/documentation/javascript/load-maps-js-api#dynamic-library-import */
    })({key: "{{ google_maps_key }}", v: "weekly", libraries: "places"});
  </script>
  {% endif %}
  {% endblock %}
  ```
- The Dynamic Library Import pattern loads the API lazily — only fetches the full ~200KB when `google.maps.importLibrary()` is first called. This avoids blocking page load.
- **Alternative (simpler)**: If the Dynamic Library Import seems complex, conditionally load the classic `<script>` tag only inside the `head_maps` block — still per-page, just eagerly for those pages:
  ```html
  {% block head_maps %}
  {% if google_maps_key %}
  <script src="https://maps.googleapis.com/maps/api/js?key={{ google_maps_key }}&libraries=places&callback=initMapsReady" async defer></script>
  {% endif %}
  {% endblock %}
  ```

### Step 6.2 — Create shared maps utility
- **New file**: `services/frontend/app/static/js/maps-utils.js` (named `maps-utils.js` to avoid confusion with `map.js` — the map page component)
- Loaded via `<script src="/static/js/maps-utils.js">` in the `head_maps` block (only on pages that need it)
- Functions:
  - `initMapsReady()` — global callback when API loads; sets `window.mapsReady = true` and dispatches `mapsReady` custom event on `document`
  - `initAddressAutocomplete(inputId, options)` — attaches Places Autocomplete to an `<input>`, returns Autocomplete instance. On `place_changed`: extracts lat/lng, formatted address, Eircode (`postal_code` from `address_components`), populates hidden lat/lng fields and eircode field. Uses `componentRestrictions: { country: 'ie' }` for Ireland focus.
  - `initEircodeResolver(eircodeInputId, addressInputId, latId, lngId)` — on Eircode input blur/enter, geocodes the Eircode and populates address + lat/lng fields
  - `renderStaticMap(containerId, lat, lng, options)` — creates a Google Map in a container with a marker
  - `renderDirections(containerId, origin, destination)` — renders directions between two points
  - `geocodeAddress(address)` — promise-based client-side geocoding using `google.maps.Geocoder`
- All functions check `window.mapsReady` and gracefully degrade (no-op + console.debug) if the API isn't loaded

---

## Phase 7: Frontend — Form Integration

### Step 7.1 — Job modal autocomplete + map preview *(depends on 6.2)*
- **File**: `services/frontend/app/templates/partials/job_modal.html`
- The Location section currently has `id="address"` (with `name="address"`) and `id="eircode"` (with `name="eircode"`) — keep these existing IDs as-is (HTMX `json-enc` serialises by `name` attribute, but `initAddressAutocomplete()` finds elements by `id`)
- Changes to the Location section (~line 451):
  - Add hidden inputs below the address/eircode fields:
    ```html
    <input type="hidden" id="latitude" name="latitude"
           value="{{ job.latitude if job and job.latitude else '' }}">
    <input type="hidden" id="longitude" name="longitude"
           value="{{ job.longitude if job and job.longitude else '' }}">
    ```
  - Add a map preview container below:
    ```html
    <div id="job-map-preview" class="mt-3 rounded-xl overflow-hidden"
         style="height: 200px; display: none;"></div>
    ```
  - Initialize autocomplete via Alpine.js `x-init` on the Location `<div>`:
    ```javascript
    x-init="
      if (window.mapsReady) {
        initAddressAutocomplete('address', {
          latField: 'latitude', lngField: 'longitude',
          eircodeField: 'eircode', mapPreview: 'job-map-preview'
        });
        initEircodeResolver('eircode', 'address', 'latitude', 'longitude');
      }
    "
    ```
  - On autocomplete `place_changed`: populate lat/lng hidden fields, populate eircode field, show map preview with pin
  - On eircode blur: resolve eircode → populate address + lat/lng + show map preview
- **Update the `hx-on::config-request` handler** (~line 192) to coerce lat/lng from strings to floats:
  - Currently coerces: `['customer_id', 'assigned_to']` (empty→null for integer fields)
  - Add lat/lng coercion:
    ```javascript
    /* Coerce lat/lng strings to floats or null */
    ['latitude', 'longitude'].forEach(function(k) {
        if (p[k] !== undefined && p[k] !== '' && p[k] !== null) {
            p[k] = parseFloat(p[k]);
            if (isNaN(p[k])) { p[k] = null; }
        } else {
            p[k] = null;
        }
    });
    ```
  - This ensures the JSON payload sent to `/api/jobs/` contains `53.3498` (float) not `"53.3498"` (string)

### Step 7.2 — Customer form autocomplete *(parallel with 7.1)*
- **File**: `services/frontend/app/templates/partials/customer_modal.html`
- The address and eircode inputs currently have `name="address"` and `name="eircode"` but **no `id` attributes**. Add IDs to enable autocomplete:
  - `id="customer-address"` on the address input (distinct from job modal's `id="address"` since both modals can coexist in the DOM)
  - `id="customer-eircode"` on the eircode input
- Add hidden inputs for `latitude` and `longitude` (with `id="customer-latitude"`, `id="customer-longitude"`)
- Initialize autocomplete targeting the `customer-` prefixed IDs
- The customer modal form uses `hx-ext="json-enc"` — add the same `parseFloat` coercion for lat/lng in its `hx-on::config-request` handler

### Step 7.3 — Job modal inline customer creation
- **File**: `services/frontend/app/templates/partials/job_modal.html`
- The Alpine.js `newCustomerForm` data object (line ~28) currently has:
  ```javascript
  newCustomerForm: {
      first_name: '', last_name: '', email: '', phone: '',
      company: '', address: '', eircode: ''
  }
  ```
  Add `latitude: null, longitude: null` to the object. Also update `resetNewCustomerForm()` to reset them.
- The `createCustomerAndSelect()` function (line ~58) builds the payload manually:
  ```javascript
  const payload = {
      first_name: firstName, last_name: lastName,
      email: ..., phone: ..., company: ...,
      address: this.newCustomerForm.address.trim() || null,
      eircode: this.newCustomerForm.eircode.trim() || null
  };
  ```
  Add `latitude: this.newCustomerForm.latitude, longitude: this.newCustomerForm.longitude` to this payload.
- Add hidden inputs for lat/lng inside the inline customer form section, and wire autocomplete to populate `this.newCustomerForm.latitude` / `this.newCustomerForm.longitude` via Alpine's `x-model`.
- Add a small inline customer address field with autocomplete (same `initAddressAutocomplete()` call, targeting the inline form's address input ID)

---

## Phase 8: Frontend — Calendar Sidebar Map

### Step 8.1 — Add map to job detail sidebar/panel *(depends on 6.2)*
- Identify the existing job detail display in the calendar page (likely in `calendar.html` or a partial shown when clicking a job event)
- Add a map container below the job details:
  ```html
  <div id="sidebar-map" class="rounded-xl overflow-hidden mt-4"
       style="height: 200px;" x-show="selectedJob?.latitude && selectedJob?.longitude">
  </div>
  ```
- When a job is selected and has lat/lng, call `renderStaticMap('sidebar-map', job.latitude, job.longitude)` to show the location
- If the job has no coordinates but has an address, geocode client-side via `geocodeAddress()` and display (with the result cached in-memory to avoid repeat calls for the same job)
- Add a "Get Directions" link that opens Google Maps in a new tab:
  ```html
  <a :href="`https://www.google.com/maps/dir/?api=1&destination=${selectedJob.latitude},${selectedJob.longitude}`"
     target="_blank" rel="noopener noreferrer">
    Get Directions
  </a>
  ```

---

## Phase 9: Frontend — Dedicated Map View Page

### Step 9.1 — Backend route for map page *(depends on Phase 4)*
- **New route in**: `services/frontend/app/routes/map.py`
- `GET /map` — renders the map page template. The page itself fetches jobs client-side via `authFetch()` (same pattern as calendar page) — the Python route just serves the template.
- Register the route in `services/frontend/app/main.py` and add it to the **frontend API proxy exclusion** list in `api_proxy.py` (so `/map` hits the frontend route, not the proxy).

### Step 9.2 — Map page template
- **New file**: `services/frontend/app/templates/pages/map.html`
- Extends `base.html`, uses `{% block head_maps %}` to load the Maps API
- Full-page Google Map with:
  - Pins for all scheduled jobs (color-coded by status/priority)
  - Info windows showing job title, customer name, time, address
  - Click on pin → link to edit job modal or navigate to calendar date
  - Filter controls: date range, status, assigned employee
  - Cluster markers when zoomed out (use `@googlemaps/markerclusterer` from CDN)

### Step 9.3 — Map page JavaScript
- **New file**: `services/frontend/app/static/js/map-page.js` (named `map-page.js` to clearly distinguish from `maps-utils.js`)
- Alpine.js component `mapViewApp()`:
  - Loads jobs via `authFetch('/api/jobs/calendar?start_date=...&end_date=...')` — this returns `CalendarJobResponse` objects which now include `latitude`, `longitude`, and `address` (added in Phase 4)
  - Filters out jobs without coordinates (`latitude !== null && longitude !== null`)
  - Renders markers on the map, color-coded by `status` or `priority`
  - Handles filter changes, date navigation (month forward/back like calendar page)
  - Info window content with job details + "Get Directions" link

### Step 9.4 — Add navigation link
- **File**: `services/frontend/app/templates/base.html` — add "Map" link to **both** the desktop navigation (near Calendar, Customers, Employees, ~line 275) and the mobile sidebar navigation (~line 364)
- Use a map icon (SVG) consistent with the existing nav style
- Hide for `superadmin` role (same as Calendar, Employees, Customers links)
- Only show the link when `google_maps_key` is configured:
  ```html
  {% if google_maps_key %}
  <a href="/map" class="...">Map</a>
  {% endif %}
  ```

---

## Phase 10: Directions / Route Planning

> **Note:** This phase uses the [Google Directions API](https://developers.google.com/maps/documentation/directions/overview) which is billed separately from the Maps JavaScript API and Geocoding API. Review pricing at [Google Maps Platform Pricing](https://mapsplatform.google.com/pricing/) before enabling. The Directions API costs $5.00 per 1,000 requests (as of March 2026). This phase can be deferred without affecting Phases 1-9.

### Step 10.1 — Route mode on map page *(depends on 9.3)*
- In the map page Alpine.js component, add a "Plan Route" toggle mode:
  - User clicks pins to add jobs to a route (ordered list, shown in sidebar)
  - Draw route between selected jobs using the client-side `google.maps.DirectionsService`
  - Show total estimated travel time and distance in the sidebar
  - "Optimize Route" button sends waypoints with `optimizeWaypoints: true` to reorder for shortest route
  - "Clear Route" button resets to pin-only view
- All Directions API calls happen client-side (Google Maps JS API) — no backend changes needed
- Graceful degradation: if only one job is selected, show a "Select at least 2 jobs" message

### Step 10.2 — Distance display in job detail (Future Enhancement)
- When viewing a job with coordinates + an employee with a known base location (if available), show estimated travel time
- **Prerequisite**: This requires tracking employee base locations (address/lat/lng on the `employees` table) which is not currently in the schema
- **Recommendation**: Defer this to a separate plan focused on employee location management. Do not add `latitude`/`longitude` to the employees table in this migration — scope creep increases risk.

---

## Phase 11: Testing

### Step 11.1 — maps-access-service tests
- **File**: `services/maps-access-service/app/tests/test_routes.py`
- Mock `httpx.AsyncClient` responses from Google Geocoding API (same pattern as other services — mock at the module-level client variable)
- Test: geocode endpoint returns correct lat/lng and formatted address
- Test: geocode-eircode returns address + coordinates for valid Eircode
- Test: reverse-geocode returns address for valid lat/lng
- Test: graceful degradation when server key is empty → returns `{ "available": false }`
- Test: graceful degradation when Google API returns error → returns structured error response, not 500
- Test: health endpoint returns 200

### Step 11.2 — DB-access service tests
- **File**: `services/job-db-access-service/tests/` — update existing job tests to include lat/lng in create/update payloads; verify lat/lng are stored and returned in `JobResponse` and `CalendarEventResponse`
- **File**: `services/customer-db-access-service/tests/` — same for customer schemas

### Step 11.3 — BL service tests
- **File**: `services/job-bl-service/app/tests/` — test that job-bl auto-geocodes when address provided without lat/lng (mock `_maps_client` HTTP calls); test that lat/lng pass through correctly in requests/responses; test graceful degradation when maps-access-service is unavailable (mock raises `httpx.ConnectError`)
- **File**: `services/customer-bl-service/app/tests/` — same pattern
- Verify `CalendarJobResponse` includes lat/lng and address fields

### Step 11.4 — Frontend tests
- **File**: `services/frontend/app/tests/` — test job modal renders hidden lat/lng inputs and map preview container; test customer form includes lat/lng hidden fields; test map page route returns 200 with correct template; test map nav link appears only when `google_maps_key` is set (and is hidden when empty)

### Step 11.5 — Integration tests
- **File**: `tests/integration/test_job_flow.py` — add test: create job with address → verify lat/lng populated in response (requires maps-access-service running in Docker)
- **File**: `tests/integration/` — test Eircode resolution flow end-to-end
- **File**: `tests/integration/` — test graceful degradation: create job with address when maps-access-service is stopped → job created successfully without lat/lng

---

## Relevant Files

### New Files
| File | Purpose |
|------|---------|
| `services/maps-access-service/` | Entire new service directory |
| `services/frontend/app/static/js/maps-utils.js` | Shared maps utility (autocomplete, map rendering, eircode resolver) |
| `services/frontend/app/static/js/map-page.js` | Map page Alpine.js component |
| `services/frontend/app/templates/pages/map.html` | Dedicated map page template |
| `services/frontend/app/routes/map.py` | Map page route handler |
| `services/shared/migrations/versions/20260311_0005_add_geocoordinates.py` | Lat/lng migration (revision `0005`, down_revision `0004`) |

### Modified Files
| File | Changes |
|------|---------|
| `services/shared/common/config.py` | Add `google_maps_browser_key`, `google_maps_server_key`, `maps_service_url` |
| `.env.example` | Add `GOOGLE_MAPS_BROWSER_KEY`, `GOOGLE_MAPS_SERVER_KEY` |
| `docker-compose.yml` | Add maps-access-service container (`expose: ["8009"]`, no NGINX dependency), pass env vars |
| `services/nginx/nginx.conf` | CSP header (with documented `unsafe-eval` trade-off), update Permissions-Policy to `geolocation=(self)` |
| `services/nginx/nginx-ci.conf` | Same CSP + Permissions-Policy changes |
| `services/job-db-access-service/app/models/job.py` | Add `latitude`/`longitude` columns |
| `services/job-db-access-service/app/schemas/job.py` | Add lat/lng to `JobCreate`, `JobUpdate`, `JobResponse`, `CalendarEventResponse`; add `location` to `CalendarEventResponse` |
| `services/customer-db-access-service/app/models/customer.py` | Add `latitude`/`longitude` columns |
| `services/customer-db-access-service/app/schemas/` | Add lat/lng to customer schemas |
| `services/job-bl-service/app/service_client.py` | Add `_maps_client`, geocode on create/update |
| `services/job-bl-service/app/schemas.py` | Add lat/lng to job schemas + `CalendarJobResponse`; add `address` to `CalendarJobResponse` |
| `services/customer-bl-service/app/service_client.py` | Add `_maps_client`, geocode on create/update |
| `services/customer-bl-service/app/schemas.py` | Add lat/lng fields |
| `services/frontend/app/templates/base.html` | Add `{% block head_maps %}`, add Map nav link (conditional on `google_maps_key`) |
| `services/frontend/app/templates/partials/job_modal.html` | Hidden lat/lng inputs, map preview container, `x-init` autocomplete, `parseFloat` coercion in `hx-on::config-request`, lat/lng in `newCustomerForm` + `createCustomerAndSelect()` payload |
| `services/frontend/app/templates/partials/customer_modal.html` | Add `id="customer-address"` / `id="customer-eircode"`, hidden lat/lng inputs, autocomplete init |
| `services/frontend/app/main.py` | Inject `google_maps_key` Jinja2 global, register map route |

---

## Verification Checklist

1. **Migration**: Run `docker-compose up -d --build` → confirm migration-runner applies `0004` without errors → verify `latitude` and `longitude` columns exist on `jobs` and `customers` tables
2. **Config**: `docker-compose exec frontend env | grep GOOGLE_MAPS` shows the browser key; `docker-compose exec maps-access-service env | grep GOOGLE_MAPS` shows the server key (and NOT the browser key)
3. **maps-access-service isolation**: `curl http://localhost/api/v1/maps/geocode` returns NGINX 404/502 (no route exists) — confirms the service is unreachable from outside
4. **maps-access-service tests**: `cd services/maps-access-service && pytest app/tests/ -v` — all pass
5. **BL integration tests**: `cd services/job-bl-service && pytest app/tests/ -v` — all pass including geocoding tests; `cd services/customer-bl-service && pytest app/tests/ -v` — same
6. **Frontend autocomplete**: Open job modal → type an Irish address → verify Places dropdown appears → select → eircode auto-fills → lat/lng hidden fields populated → map preview renders
7. **Eircode → address**: Type "D02 XY45" in eircode field → tab out → address field populates → lat/lng hidden fields populated → map preview shows pin
8. **Address → eircode**: Select address via autocomplete that includes postal code → eircode field auto-fills
9. **Customer modal**: Open customer modal → same autocomplete/eircode behavior as job modal → save → lat/lng stored
10. **Inline customer creation**: In job modal, create new customer with address → verify lat/lng sent in payload
11. **Calendar sidebar**: Click a job with coordinates on calendar → sidebar shows map with pin + "Get Directions" link
12. **Map page**: Navigate to /map → see all jobs with coordinates as pins → click pin → see job info window → verify no pins for jobs without coordinates
13. **Map page filters**: Change date range → pins update; filter by status → pins filter correctly
14. **Graceful degradation (no key)**: Remove `GOOGLE_MAPS_BROWSER_KEY` env var → reload → forms still work as plain text inputs, no JS errors, map sections hidden, Map nav link hidden
15. **Graceful degradation (service down)**: Stop maps-access-service → create a job with address → job created successfully (without lat/lng) → no 500 errors
16. **Run all service tests**: `powershell -File scripts/run-all-tests.ps1` — all green
17. **Security**: Verify CSP headers via browser DevTools Network tab; confirm no mixed content warnings; confirm API keys are properly restricted in Google Cloud Console; confirm maps-access-service has no NGINX upstream

---

## Architecture Decisions

| Decision | Rationale |
|----------|-----------|
| **Dedicated `maps-access-service` (port 8009)** | Follows the existing `BL → Access → External` pattern. Access-layer services wrap external data sources — Google Maps API is treated the same as PostgreSQL. |
| **No NGINX upstream for maps-access-service** | DB-access services (8001-8003) are protected by having **zero** NGINX upstream blocks — NGINX simply has no route to them. maps-access-service follows the same pattern. Adding an upstream would create an unnecessary attack surface. |
| **No maps-bl-service** | BL services (job-bl, customer-bl) already have the business context needed to decide when/how to geocode. Adding another BL service would be unnecessary indirection. |
| **Two API keys** | Browser key (HTTP referrer restricted) for frontend JS API; server key (IP restricted) for maps-access-service only. Keys never cross layers. |
| **Redis DB5 geocode cache** | Persists across container restarts (unlike in-memory LRU), consistent with the project's existing Redis caching strategy (DB0=auth, DB1=user-bl, DB2=job-bl, DB3=customer-bl, DB4=admin-bl). Falls back to in-memory cache if Redis is unavailable — same resilience pattern. |
| **Graceful degradation** | If no Google Maps keys are configured (or API is down), everything works as before — plain text address/eircode fields, no maps. Follows the same resilience pattern as Redis. |
| **On-demand Maps JS API loading** | Only loaded on pages that need it (via `{% block head_maps %}`), not globally in `base.html`. Avoids ~200KB overhead on login, customer list, and other pages with no map features. |
| **`maps-utils.js` not `maps.js`** | Distinct from `map-page.js` — avoids confusion between the shared utility library and the map page component. |
| **Eircode bidirectional** | Frontend handles both directions via the Places/Geocoding JS API (no backend round-trip needed for interactive use). Backend geocodes on create/update for stored coordinates. |
| **Ireland region bias** | All geocoding calls use `region=ie` and `componentRestrictions: {country: 'ie'}` for accurate Irish address/Eircode resolution. |
| **Lat/lng stored as `DOUBLE PRECISION`** | Sufficient precision for GPS coordinates (~15 decimal digits). SQLAlchemy `Float` maps to this. |
| **No auth in maps-access-service** | Access-layer services never perform authentication — this matches DB-access services. |
| **Server key stays in maps-access-service only** | BL services call maps-access-service via httpx — they never see the Google API key. Single point of key management. |
| **Lat/lng added to CalendarEventResponse + CalendarJobResponse** | The map page (Phase 9) reuses the calendar endpoint to fetch jobs — without coordinates in the calendar response, a separate endpoint would be needed. Adding them to the existing schema is cleaner. |
| **`parseFloat` coercion in config-request handler** | HTMX `json-enc` serialises hidden input values as strings. Without explicit coercion, the API receives `"53.3498"` (string) instead of `53.3498` (float). This matches the existing pattern of coercing `customer_id` and `assigned_to` from strings. |
| **Distinct element IDs across modals** | Job modal uses `id="address"` / `id="eircode"` (existing). Customer modal uses `id="customer-address"` / `id="customer-eircode"` (new). Both modals can coexist in the DOM — shared IDs would cause `getElementById` collisions. |
| **Phase 10 deferred as optional** | Directions API is billed separately. Core value (autocomplete, map view, pins) is delivered in Phases 1-9. Route planning can be added later without schema changes. |

### Scope

**Included (Phases 1-9)**: Address autocomplete, geocoding on save, map preview in forms, Eircode↔address resolution, calendar sidebar map, dedicated map view page with pins and filters.

**Included (Phase 10 — optional, deferred)**: Route planning between jobs, travel time estimates.

**Excluded**: Distance matrix optimization, employee base locations/tracking, real-time vehicle tracking, offline maps, geofencing.

---

## Phase Dependencies

```
Phase 1 (maps-access-service) ─┐
Phase 2 (config/infra)         ─┼──→ Phase 4 (BL integration) ──→ Phase 7 (form integration)
Phase 3 (DB schema — 0005)     ─┘                                      │
                                                                       ├──→ Phase 8 (calendar sidebar)
Phase 5 (NGINX security) ──────────────────────────────────────────────┘
                                                                       │
Phase 6 (maps utility) ────────────────────────────────────────────────┘
                                                                       │
                                                                       └──→ Phase 9 (map page) ──→ Phase 10 (directions — optional)

Phase 11 (testing) — runs alongside all phases
```

Phases 1, 2, 3, 5, and 6 can run in parallel.
Phase 4 depends on Phases 1 + 3.
Phase 7 depends on Phases 4 + 5 + 6.
Frontend phases (8–10) depend on Phase 7.
Phase 10 is optional and can be deferred indefinitely.

---

## Codebase Audit Notes (March 2026)

> These notes were generated by auditing the actual codebase against this plan. They capture findings that inform implementation details. Update this section when the codebase changes.

### Migration State
- Latest migration is `0004` (`20260310_0004_add_user_permissions.py`), adding a `user_permissions` table
- The geocoordinates migration will therefore be `0005` with `down_revision = "0004"`
- Migration `0003` (`20260306_0003_multi_employee_jobs.py`) added multi-employee support (junction table pattern)

### Current DB Schema (no lat/lng yet)
- `jobs` table: has `location` (String 500) and `eircode` (String 10) — no `latitude`/`longitude`
- `customers` table: has `address` (Text) and `eircode` (String 10) — no `latitude`/`longitude`
- `CalendarEventResponse` (DB layer): `id`, `title`, `start_time`, `end_time`, `all_day`, `status`, `priority`, `color`, `customer_id` — no lat/lng, no location/address
- `CalendarJobResponse` (BL layer): same fields as above plus `assigned_to` — no lat/lng, no address

### Frontend Template State
- `base.html` has blocks: `{% block head %}` (line 227) and `{% block content %}` (line 383) — no `head_maps` block exists yet
- `authFetch()` is defined at line 519 of `base.html` (not lines 306-329 as previously referenced)
- Desktop nav links start at ~line 275; mobile sidebar toggle at ~line 364 — both need the Map link
- All nav items (Calendar, Employees, Customers) are hidden for superadmin via `x-show` — Map link should follow this pattern
- No Jinja2 template global for `google_maps_key` exists — `main.py` uses plain `Jinja2Templates(directory=...)` with no globals

### Modal State
- Job modal: `id="address"` and `id="eircode"` inputs **exist** — autocomplete can target these directly
- Customer modal: inputs only have `name="address"` and `name="eircode"` — **no `id` attributes** — must add `id="customer-address"` and `id="customer-eircode"` as the plan specifies
- Customer modal uses Alpine.js `@submit.prevent` (not HTMX submission) — lat/lng coercion approach differs from the job modal's `hx-on::config-request`

### NGINX State
- `Permissions-Policy` blocks all geolocation: `geolocation=()` — must change to `geolocation=(self)` in **both** `nginx.conf` and `nginx-ci.conf`
- **No CSP header exists in either config** — adding one is a net security improvement even with the required `unsafe-eval` for Google Maps JS API
- No upstream blocks exist for any DB-access services (8001-8003) — maps-access-service follows this same isolation pattern

### Service Client State
- Job BL `service_client.py`: has `_job_client`, `_customer_client`, `_user_client` — no `_maps_client`
- Customer BL `service_client.py`: has `_customer_client`, `_job_client` — no `_maps_client`
- Field translation: BL `address` ↔ DB `location` is already handled — new `latitude`/`longitude` fields use the same name in both layers (no translation needed)
- Redis cache key prefixes: job-bl uses `job:bl:*`, customer-bl uses `customer:bl:*` — maps-access-service would use Redis DB5 with `maps:geocode:*` prefix (DB4 is used by admin-bl)

### Frontend JS/Routes State
- No maps-related JS files exist (`maps-utils.js`, `map-page.js` — both need creation)
- No `map.py` route file exists — needs creation
- Route registration in `main.py` (lines 174-181): `auth`, `calendar`, `customers`, `employees`, `profile`, `settings`, `admin`, `api_proxy` — map route will be added here
- No `pages/map.html` template exists — needs creation
