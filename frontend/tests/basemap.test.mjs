import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

let server;
let buildStyleSpec;
let prepareEsriVectorStyle;
let missingBasemapProvider;
let useStudioStore;
let SettingsForm;
let BASEMAP_GROUPS;
let hillshadeTileUrl;
const empty = { carto_api_key: "", tianditu_token: "" };
const configured = { carto_api_key: "carto & key", tianditu_token: "tdt & token" };

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL("..", import.meta.url)),
    configFile: false,
    server: { middlewareMode: true },
    appType: "custom",
  });
  ({ buildStyleSpec, missingBasemapProvider, prepareEsriVectorStyle } = await server.ssrLoadModule("/src/components/MapCanvas.tsx"));
  ({ useStudioStore } = await server.ssrLoadModule("/src/store/useStudioStore.ts"));
  ({ SettingsForm } = await server.ssrLoadModule("/src/components/SettingsModal.tsx"));
  ({ BASEMAP_GROUPS } = await server.ssrLoadModule("/src/types/studio.ts"));
  ({ hillshadeTileUrl } = await server.ssrLoadModule("/src/utils/basemap.ts"));
});

after(async () => { await server?.close(); });

test("missing service parameters use the offline style", () => {
  for (const [kind, provider] of [
    ["positron", "CARTO"], ["dark", "CARTO"], ["voyager", "CARTO"],
    ["tianditu_vec", "天地图"], ["tianditu_img", "天地图"], ["tianditu_ter", "天地图"],
  ]) {
    assert.equal(missingBasemapProvider(kind, { ...empty, carto_api_key: "  " }), provider);
    assert.deepEqual(buildStyleSpec(kind, empty), buildStyleSpec("offline", empty));
  }
  assert.equal(missingBasemapProvider("offline", empty), null);
  assert.equal(missingBasemapProvider("osm", empty), null);
  assert.match(buildStyleSpec("osm", empty).sources.basemap.tiles[0], /tile\.openstreetmap\.org/);
});

test("CARTO styles include the encoded key", () => {
  for (const [kind, labeled, plain] of [
    ["positron", "light_all", "light_nolabels"], ["dark", "dark_all", "dark_nolabels"],
    ["voyager", "voyager", "voyager_nolabels"],
  ]) {
    for (const [showLabels, layer] of [[true, labeled], [false, plain]]) {
      const style = buildStyleSpec(kind, configured, showLabels);
      assert.equal(missingBasemapProvider(kind, configured), null);
      assert.equal(style.sources.basemap.tiles[0],
        `https://basemaps.cartocdn.com/rastertiles/${layer}/{z}/{x}/{y}.png?key=carto%20%26%20key`);
      assert.match(style.sources.basemap.attribution, /CARTO/);
    }
  }
});

test("Tianditu styles place Chinese labels above the base tiles", () => {
  for (const [kind, base, labels] of [
    ["tianditu_vec", "vec", "cva"], ["tianditu_img", "img", "cia"], ["tianditu_ter", "ter", "cta"],
  ]) {
    const style = buildStyleSpec(kind, configured);
    assert.equal(missingBasemapProvider(kind, configured), null);
    for (const [source, layer] of [["basemap", base], ["labels", labels]]) {
      const urls = style.sources[source].tiles;
      assert.equal(urls.length, 8);
      urls.forEach((url, index) => {
        assert.ok(url.startsWith(`https://t${index}.tianditu.gov.cn/${layer}_w/wmts?`));
        assert.ok(url.includes(`LAYER=${layer}&`));
        assert.ok(url.includes("TILEMATRIXSET=w"));
        assert.ok(url.includes("TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&tk=tdt%20%26%20token"));
      });
    }
    assert.deepEqual(style.layers.map((layer) => layer.source), ["basemap", "labels"]);
    const plain = buildStyleSpec(kind, configured, false);
    assert.equal(plain.sources.labels, undefined);
    assert.deepEqual(plain.layers.map((layer) => layer.source), ["basemap"]);
  }
});

test("public basemaps and 3D terrain use their respective sources", () => {
  const imageryStyle = buildStyleSpec("tianditu_img", configured, false);
  assert.equal(imageryStyle.sources.labels, undefined);
  assert.equal(imageryStyle.terrain, undefined);
  for (const kind of ["esri_street", "esri_topo", "esri_imagery"]) {
    assert.equal(missingBasemapProvider(kind, empty), null);
  }
  assert.match(buildStyleSpec("esri_street", empty), /de26a3cf4cc9451298ea173c4b324736/);
  assert.match(buildStyleSpec("esri_topo", empty), /7dc6cea0b1764a1f9af2e679f642f0f5/);
  const imagery = buildStyleSpec("esri_imagery", empty, true);
  assert.match(imagery.sources.basemap.tiles[0], /World_Imagery\/MapServer/);
  assert.match(imagery.sources.labels.tiles[0], /World_Boundaries_and_Places\/MapServer/);
  assert.deepEqual(imagery.layers.map((layer) => layer.source), ["basemap", "labels"]);
  assert.equal(buildStyleSpec("esri_imagery", empty, false).sources.labels, undefined);
});

test("Esri vector labels can be hidden without removing map features", () => {
  const style = {
    version: 8, sources: { esri: { type: "vector", url: "https://example.com" } },
    layers: [
      { id: "roads", type: "line", source: "esri" },
      { id: "places", type: "symbol", source: "esri", layout: { "text-field": "{name}" } },
      { id: "icons", type: "symbol", source: "esri", layout: { "icon-image": "marker" } },
    ],
  };
  const labeled = prepareEsriVectorStyle(style, true);
  const plain = prepareEsriVectorStyle(style, false);
  assert.equal(labeled.layers.length, 3);
  assert.deepEqual(plain.layers.map((layer) => layer.id), ["roads", "icons"]);
  assert.match(plain.sources.esri.tiles[0], /World_Basemap_v2\/VectorTileServer\/tile/);
  assert.equal(style.layers.length, 3);
});

test("hillshade is independent of basemap selection", async () => {
  assert.match(hillshadeTileUrl("offline"), /Elevation\/World_Hillshade\/MapServer/);
  assert.match(hillshadeTileUrl("dark"), /Elevation\/World_Hillshade_Dark\/MapServer/);
  assert.ok(BASEMAP_GROUPS.every((group) => group.options.every(([id]) => !id.includes("hillshade"))));
  const previous = useStudioStore.getState();
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async (url, init) => {
      assert.equal(url, "/api/settings/preferences/hillshade-overlay");
      return new Response(init.body, { status: 200 });
    };
    const pending = useStudioStore.getState().setHillshadeOverlay(true);
    assert.equal(useStudioStore.getState().hillshadeOverlay, true);
    await pending;
    globalThis.fetch = async () => new Response('{"detail":"失败"}', { status: 500 });
    await useStudioStore.getState().setHillshadeOverlay(false);
    assert.equal(useStudioStore.getState().hillshadeOverlay, true);
  } finally {
    globalThis.fetch = originalFetch;
    useStudioStore.setState(previous, true);
  }
});

test("basemap groups follow the requested order without OpenTopoMap", () => {
  assert.deepEqual(BASEMAP_GROUPS.map((group) => group.label), [
    "免费底图", "CARTO", "Esri / ArcGIS Online", "天地图",
  ]);
  assert.ok(BASEMAP_GROUPS.every((group) => group.options.every(([id]) => id !== "opentopo")));
  assert.ok(BASEMAP_GROUPS.every((group) => group.options.every(([id]) => id !== "tianditu_3d")));
});

test("terrain is independent of the selected basemap", () => {
  const previous = useStudioStore.getState();
  try {
    useStudioStore.getState().setBasemap("tianditu_img");
    useStudioStore.getState().setTerrainEnabled(true);
    useStudioStore.getState().setBasemap("esri_imagery");
    assert.equal(useStudioStore.getState().terrainEnabled, true);
    useStudioStore.getState().setBasemap("offline");
    assert.equal(useStudioStore.getState().terrainEnabled, false);
    useStudioStore.getState().setTerrainEnabled(true);
    assert.equal(useStudioStore.getState().terrainEnabled, false);
  } finally {
    useStudioStore.setState(previous, true);
  }
});

test("label changes update immediately, save in order, and recover on failure", async () => {
  const previous = useStudioStore.getState();
  const originalFetch = globalThis.fetch;
  const calls = [];
  try {
    globalThis.fetch = async (url, init) => {
      assert.equal(url, "/api/settings/preferences/basemap-labels");
      const { basemap_labels } = JSON.parse(init.body);
      calls.push(basemap_labels);
      return new Response(JSON.stringify({ basemap_labels }), { status: 200 });
    };
    const first = useStudioStore.getState().setBasemapLabels(false);
    assert.equal(useStudioStore.getState().basemapLabels, false);
    const second = useStudioStore.getState().setBasemapLabels(true);
    assert.equal(useStudioStore.getState().basemapLabels, true);
    await Promise.all([first, second]);
    assert.deepEqual(calls, [false, true]);

    globalThis.fetch = async () => new Response(JSON.stringify({ detail: "保存失败" }), { status: 500 });
    await useStudioStore.getState().setBasemapLabels(false);
    assert.equal(useStudioStore.getState().basemapLabels, true);
    assert.equal(useStudioStore.getState().toast, "保存失败");
  } finally {
    globalThis.fetch = originalFetch;
    useStudioStore.setState(previous, true);
  }
});

test("settings opens on the requested step and shows basemap fields on step three", () => {
  const previous = useStudioStore.getState();
  const env = {
    preferences: null,
    credentials: { provider: "deepseek", model: "example", base_url: "https://example.com", configured: false },
  };
  try {
    const render = () => renderToStaticMarkup(createElement(SettingsForm, {
      initialEnv: env, initialStep: useStudioStore.getState().settingsInitialStep,
    }));

    useStudioStore.getState().setSettingsOpen(true);
    assert.equal(useStudioStore.getState().settingsInitialStep, 0);
    assert.match(render(), /连接 AI 模型/);
    assert.doesNotMatch(render(), /底图服务配置（选填）/);

    useStudioStore.getState().setSettingsOpen(false);
    useStudioStore.getState().setSettingsOpen(true, 2);
    const thirdStep = render();
    assert.match(thirdStep, /设置工作习惯/);
    assert.match(thirdStep, /底图服务配置（选填）/);
    assert.match(thirdStep, /天地图 Key \(tk\)/);
    assert.match(thirdStep, /id="tianditu_token"/);
    assert.match(thirdStep, /href="https:\/\/carto\.com\/basemaps\/apikey\/" target="_blank" rel="noopener noreferrer"/);
    assert.match(thirdStep, /href="http:\/\/lbs\.tianditu\.gov\.cn\/" target="_blank" rel="noopener noreferrer"/);
    assert.match(thirdStep, /非商用每月最高 500 万次/);

    useStudioStore.getState().setSettingsOpen(false);
    useStudioStore.getState().setSettingsOpen(true);
    assert.equal(useStudioStore.getState().settingsInitialStep, 0);
  } finally {
    useStudioStore.setState(previous, true);
  }
});
