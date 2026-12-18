import type { BasemapConfig, BasemapKind } from "../types/studio";

export function hillshadeTileUrl(basemap: BasemapKind): string {
  const service = basemap === "dark" ? "World_Hillshade_Dark" : "World_Hillshade";
  return `https://server.arcgisonline.com/ArcGIS/rest/services/Elevation/${service}/MapServer/tile/{z}/{y}/{x}`;
}

export function missingBasemapProvider(basemap: BasemapKind, config: BasemapConfig): "CARTO" | "天地图" | null {
  if ((basemap === "positron" || basemap === "dark" || basemap === "voyager") && !config.carto_api_key.trim()) return "CARTO";
  if ((basemap === "tianditu_vec" || basemap === "tianditu_img" || basemap === "tianditu_ter") && !config.tianditu_token.trim()) return "天地图";
  return null;
}
