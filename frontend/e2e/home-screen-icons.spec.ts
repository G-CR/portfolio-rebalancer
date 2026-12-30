import { expect, test } from "@playwright/test";

test("home screen icon metadata and files work before login on all routes", async ({ request }) => {
  for (const route of ["/", "/performance"]) {
    const response = await request.get(route);
    expect(response.ok()).toBeTruthy();
    const html = await response.text();
    expect(html).toContain('rel="icon"');
    expect(html).toContain('rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png"');
    expect(html).toContain('rel="manifest" href="/manifest.json"');
  }
  const manifestResponse = await request.get("/manifest.json");
  expect(manifestResponse.ok()).toBeTruthy();
  expect(manifestResponse.headers()["content-type"]).toContain("json");
  const manifest = await manifestResponse.json();
  expect(manifest.name).toBe("\u7ec4\u5408\u6821\u51c6\u53f0");
  expect(manifest.start_url).toBe("/");
  expect(manifest.scope).toBe("/");
  expect(manifest.display).toBe("standalone");
  for (const size of [180, 192, 512]) {
    const path = size === 180 ? "/apple-touch-icon.png" : "/icon-" + size + ".png";
    if (size !== 180) {
      expect(manifest.icons).toEqual(expect.arrayContaining([
        expect.objectContaining({src:path, sizes:size + "x" + size, type:"image/png"}),
      ]));
    }
    const response = await request.get(path);
    expect(response.ok()).toBeTruthy();
    expect(response.headers()["content-type"]).toContain("image/png");
    const png = await response.body();
    expect(png.subarray(0,8).toString("hex")).toBe("89504e470d0a1a0a");
    expect(png.readUInt32BE(16)).toBe(size);
    expect(png.readUInt32BE(20)).toBe(size);
  }
});
