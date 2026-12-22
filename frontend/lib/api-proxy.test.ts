import assert from "node:assert/strict";
import { test } from "node:test";
import { apiRewrites } from "./api-proxy.ts";

test("local development is left alone", () => {
  assert.deepEqual(apiRewrites(undefined), []);
  assert.deepEqual(apiRewrites("  "), []);
});
test("only /api goes to the backend", () => {
  const expected = [{ source: "/api/:path*", destination: "https://api.example.com/api/:path*" }];
  assert.deepEqual(apiRewrites("https://api.example.com"), expected);
  assert.deepEqual(apiRewrites("https://api.example.com/"), expected);
  assert.equal(apiRewrites("http://localhost:8000")[0].destination, "http://localhost:8000/api/:path*");
});
test("an unsafe or partial address stops the build", () => {
  for (const bad of ["http://api.example.com", "https://api.example.com/v1", "https://u:p@api.example.com", "https://api.example.com?x=1", "api.example.com"]) {
    assert.throws(() => apiRewrites(bad), bad);
  }
});
