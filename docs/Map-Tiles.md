# Map Tiles

Every map in the clients (web Leaflet: Itinerary Studio, trip recap, link import; Android osmdroid: Itinerary Studio) draws the tile set the backend names in the `map` block of `GET /api/config`. The goal is **English place labels everywhere and a Google-Maps-like look**. Code: `backend/app/services/map_tiles.py` (pure: settings only, no network).

## Provider choice

| Candidate | English labels | Google-like | Keyless? | Verdict |
|---|---|---|---|---|
| Google Maps tiles | yes | yes | no | Not allowed: Google's terms permit its tiles only through its own SDKs/APIs. |
| OpenStreetMap standard (`tile.openstreetmap.org`) | **no** (each place's local language) | no | yes (light use, [tile usage policy](https://operations.osmfoundation.org/policies/tiles/)) | Fallback only. |
| Esri legacy `services.arcgisonline.com/…/World_Street_Map/MapServer` | yes | close | technically reachable | Not compliant: Esri says these services are in mature status and apps must move to the keyed basemap services to comply with its terms ([Esri blog](https://www.esri.com/arcgis-blog/products/developers/developers/open-source-developers-time-to-upgrade-to-the-new-arcgis-basemap-layer-service)). |
| CARTO Voyager | not guaranteed (OSM names) | fairly | no: a free key is required since 2026 (5 M requests/month non-commercial; attribution "© OpenStreetMap contributors, © CARTO") ([CARTO](https://carto.com/basemaps/apikey/)) | Possible as a custom template. |
| **Esri ArcGIS Static Basemap Tiles, `arcgis/navigation`** | **yes**: `language=en` ([languages](https://developers.arcgis.com/rest/basemap-styles/languages/)) | **yes**: a navigation-app style, red/orange roads, POI icons | no: ArcGIS Location Platform API key; first 2 M tiles/month free ([service](https://developers.arcgis.com/rest/static-basemap-tiles/)) | **Chosen.** |

No provider offers English, Google-like raster tiles keyless *and* within its terms, so:

- **Key set** (`MAP_TILE_API_KEY`) → Esri `arcgis/navigation` with English labels (`labels: "en"`).
- **No key** → OpenStreetMap, exactly the tiles the clients drew before (`labels: "local"`, honest: the labels are not English).

### Esri facts the clients rely on

From the [tile request reference](https://developers.arcgis.com/rest/static-basemap-tiles/arcgis-navigation-tile-get/):

- URL `…/static-basemap-tiles-service/v1/arcgis/navigation/static/tile/{level}/{row}/{column}` = **`{z}/{y}/{x}`** (row before column).
- `token` query parameter (API key with the `premium:user:staticbasemaptiles` privilege); `language=en` (ignored if `worldview` is set; we never set it).
- **512 × 512 px PNG**, levels 0–22; "levels are one less than standard 256-pixel tile services". So clients draw them with **tile size 512 and zoom offset −1**.
- Attribution: "Powered by Esri" plus the data attribution, always visible on the map ([Esri attribution, interactive maps](https://developers.arcgis.com/documentation/esri-and-data-attribution/interactive-maps/)). The default we send is `Powered by Esri | Sources: Esri, TomTom, Garmin, FAO, NOAA, USGS, © OpenStreetMap contributors, and the GIS User Community` (the ArcGIS styles' `copyrightText` per the [metadata reference](https://developers.arcgis.com/rest/static-basemap-tiles/arcgis-navigation-meta-data-get/)). Esri asks you to re-check it now and then: compare it with `…/arcgis/navigation/static?f=json&token=…` and override with `MAP_TILE_ATTRIBUTION` if it changed.

## The `map` block

Always present in `GET /api/config` (additive; older clients ignore it, clients fall back to OSM when it is absent or invalid):

```json
"map": {
  "provider": "esri",
  "tile_url": "https://static-map-tiles-api.arcgis.com/arcgis/rest/services/static-basemap-tiles-service/v1/arcgis/navigation/static/tile/{z}/{y}/{x}?token=<key>&language=en",
  "attribution": "Powered by <a href=\"https://www.esri.com\">Esri</a> | Sources: Esri, TomTom, Garmin, FAO, NOAA, USGS, &copy; <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a> contributors, and the GIS User Community",
  "subdomains": [],
  "max_zoom": 20,
  "tile_size": 512,
  "zoom_offset": -1,
  "labels": "en",
  "url": "<same as tile_url>"
}
```

Without a key: `{"provider": "osm", "tile_url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png", "attribution": "&copy; <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a> contributors", "subdomains": [], "max_zoom": 19, "tile_size": 256, "zoom_offset": 0, "labels": "local", "url": <same as tile_url>}`.

| Field | Meaning |
|---|---|
| `tile_url` | Leaflet template. Only client placeholders remain: `{s}` `{z}` `{x}` `{y}` `{-y}` `{r}`, **in any order** (Esri is `{z}/{y}/{x}`). Substitute by name, never by position. Always `https://`. |
| `attribution` | HTML with `<a href>` links; must stay visible on the map. |
| `subdomains` | Values for `{s}` (always a JSON array; `[]` when the template has no `{s}`). |
| `url` | Alias of `tile_url` (same value). |
| `max_zoom` | Highest **map** zoom with tiles (after `zoom_offset`). |
| `tile_size` | Tile edge in px, `256` or `512`. |
| `zoom_offset` | Added to the map zoom to get the tile level (`-1` for 512 px tiles). |
| `labels` | `"en"` when the tiles promise English labels, `"local"` for OSM. |

### What each client must do

- **Web (Leaflet):** `<TileLayer url={tile_url} attribution subdomains maxZoom maxNativeZoom tileSize={tile_size} zoomOffset={zoom_offset}>`. Without `tileSize`/`zoomOffset`, 512 px tiles are drawn at half size (geographically right, but labels half as big).
- **Android (osmdroid):** override `getTileURLString` and fill the template's placeholders by name (`{z}` → zoom, `{x}` → x, `{y}` → y, `{-y}` → 2^z−1−y), so `{z}/{y}/{x}` works. Pass `tile_size` as the tile source's `tileSizePixels`. osmdroid works in the source's own tile grid (`MapView.setTileSource` sizes the tile system from the source), so the tile index osmdroid asks for already is the provider's level: fill `{z}` with it unchanged and do **not** add `zoom_offset` (that field is for Leaflet's 256 px grid); the source's max zoom is the tile level `max_zoom + zoom_offset`. If the source is left at 256 px, 512 px tiles still line up but labels are drawn at half size; keep a meaningful User-Agent; show the attribution (copyright overlay or a text row) at all times.
- **Both:** treat the block as untrusted (https only, known placeholders, non-empty attribution) and fall back to OSM.

## Configuration

| Variable | Default | Description |
|---|---|---|
| `MAP_TILE_PROVIDER` | `auto` | `auto`: Esri when `MAP_TILE_API_KEY` is set, else OSM. `esri`, `osm`, or any other name with `MAP_TILE_URL` (custom). Misconfiguration (bad template, missing key or attribution) falls back to OSM and logs `map_tiles_fallback_osm`. |
| `MAP_TILE_API_KEY` | `""` | ArcGIS Location Platform API key (privilege `premium:user:staticbasemaptiles` only), or the custom template's key. Filled in server-side (`token=` for Esri, `{api_key}` in a custom template). **Publishable:** it reaches every browser and phone. |
| `MAP_TILE_STYLE` | `arcgis/navigation` | Esri style path, e.g. `arcgis/streets`, `open/osm-style`. |
| `MAP_TILE_URL` | `""` | Custom Leaflet template (https; `{api_key}` allowed). |
| `MAP_TILE_ATTRIBUTION` | `""` | Overrides the provider's attribution; **required** for a custom template. |
| `MAP_TILE_SUBDOMAINS` | `""` | `abc` or `a,b,c` for `{s}` templates (default `a,b,c`). |
| `MAP_TILE_MAX_ZOOM` | `0` | 1–22; `0` = provider default (OSM 19, Esri 20). |
| `MAP_TILE_SIZE` | `256` | Custom templates: `256` or `512` (512 sends `zoom_offset: -1`). |
| `MAP_TILE_LABELS` | `""` | Custom templates: label language reported to clients (default `en`). |

Example custom provider (MapTiler, key in the URL):

```bash
MAP_TILE_PROVIDER=maptiler
MAP_TILE_URL=https://api.maptiler.com/maps/streets-v2/256/{z}/{x}/{y}.png?key={api_key}
MAP_TILE_ATTRIBUTION=<a href="https://www.maptiler.com/copyright/">&copy; MapTiler</a> <a href="https://www.openstreetmap.org/copyright">&copy; OpenStreetMap contributors</a>
MAP_TILE_API_KEY=...
```

Check the provider's own terms and label language before switching.

## Turning English maps on (operator)

1. Create a free ArcGIS Location Platform account and an **API key** with only the *Static basemap tiles* privilege. Restrict it by HTTP referrer to the production origin where possible (the Android app sends no referrer, so a referrer-only restriction would block it: either leave referrers open on a dedicated key, or create a second key and keep usage alerts on).
2. Store it as the Secret Manager secret `map-tile-api-key` and append `,MAP_TILE_API_KEY=map-tile-api-key` to `SECRET_MANAGER_SECRETS` in `/opt/voyager/app.env`, then restart the app. (It is publishable, but keeping it out of `app.env` keeps it out of disk snapshots.)
3. Watch usage in the ArcGIS dashboard: 2 M tiles/month are free, then billed per 1,000 tiles.

No CSP change is needed: map tiles are images, and the Caddy CSP already allows `img-src https:`.
