import test from "node:test";
import assert from "node:assert/strict";
import { kakaoMapSearch, placeErrorText, placeLink, placeQuery, telLink } from "./places.ts";

test("검색어는 이름과 지점으로만 만들고 50자를 넘지 않는다", () => {
  assert.equal(placeQuery(" A필라테스 ", "연남점"), "A필라테스 연남점");
  assert.equal(placeQuery("A필라테스", null), "A필라테스");
  assert.equal(placeQuery("가".repeat(60), "연남점").length, 50);
});

test("카카오맵 장소 주소만 https 링크로 바꾼다", () => {
  assert.equal(placeLink("http://place.map.kakao.com/26338954"), "https://place.map.kakao.com/26338954");
  assert.equal(placeLink("https://place.map.kakao.com.evil.test/1"), null);
  assert.equal(placeLink("javascript:alert(1)"), null);
  assert.equal(placeLink(""), null);
});

test("전화·검색 링크와 오류 문구", () => {
  assert.equal(telLink("02-0000-0000"), "tel:0200000000");
  assert.equal(telLink(""), null);
  assert.equal(kakaoMapSearch("A필라테스 연남점"), `https://map.kakao.com/link/search/${encodeURIComponent("A필라테스 연남점")}`);
  assert.match(placeErrorText("connection_pending"), /아직 연결되지/);
  assert.match(placeErrorText("upstream_rate_limited"), /잠시 후/);
  assert.match(placeErrorText(), /다시 시도/);
});
