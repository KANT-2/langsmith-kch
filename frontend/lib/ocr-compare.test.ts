import test from "node:test";
import assert from "node:assert/strict";
import { cameraFor, evidenceSteps, fieldNote, ocrStatusInfo, percentBox, uprightBox, splitHighlight, uncertainFormKeys, uncertainSummary } from "./ocr-compare.ts";

test("stub/rule results are never shown as real OCR success", () => {
  assert.equal(ocrStatusInfo({ parser: "rule", ocr_status: "ocr_pending", ocr_measured: false }).isRealOcr, false);
  assert.match(ocrStatusInfo({ parser: "rule", ocr_status: "ocr_pending" }).label, /읽지 못했어요/);
  assert.equal(ocrStatusInfo({ parser: "rule", ocr_status: "text_layer", ocr_measured: false }).isRealOcr, false);
  assert.match(ocrStatusInfo({ parser: "rule", ocr_status: "stub_text" }).label, /일부 글자만/);
  const real = ocrStatusInfo({ parser: "paddleocr", ocr_status: "recognized", ocr_measured: true, ocr_engine: "paddleocr" });
  assert.equal(real.isRealOcr, true);
  assert.match(real.label, /사진 글자를 읽었어요/);
  // 실제로 읽지 않은 결과에는 "읽었어요"라고 쓰지 않는다. 안내 문장에도 사진을 읽지 않았다고 남긴다.
  for (const ocr_status of ["ocr_pending", "text_layer", "stub_text", "unavailable", "failed"]) assert.doesNotMatch(ocrStatusInfo({ ocr_status }).label, /읽었어요/);
  assert.match(ocrStatusInfo({ ocr_status: "text_layer" }).honest, /읽지 않았어요/);
  assert.equal(ocrStatusInfo({ ocr_status: "failed" }).isRealOcr, false);
  assert.equal(ocrStatusInfo({ ocr_status: "unavailable" }).isRealOcr, false);
});

test("uncertain fields map to form keys and notes", () => {
  const meta = {
    "contract.price": { present: false, uncertain: true, reason: "missing", confidence: null, source: "rule_stub", page: null, char_start: null, char_end: null, bbox: null },
    "contract.product_name": { present: true, uncertain: true, reason: "unverified_not_ocr", confidence: null, source: "rule_stub_text_layer", page: 1, char_start: 0, char_end: 5, bbox: null },
    "business.name": { present: true, uncertain: false, reason: null, confidence: 0.98, source: "ocr", page: 1, char_start: 0, char_end: 3, bbox: null },
    "payment.method": { present: true, uncertain: true, reason: "low_confidence", confidence: 0.4, source: "ocr", page: 1, char_start: 0, char_end: 2, bbox: null },
  };
  assert.deepEqual(uncertainFormKeys(meta).sort(), ["method", "price", "product"].sort());
  assert.equal(fieldNote("contract.price", meta), "문서에서 읽지 못했어요. 직접 채워 주세요.");
  assert.match(fieldNote("payment.method", meta), /흐려요/);
  assert.equal(fieldNote("business.name", meta), "");
  assert.equal(uncertainSummary(meta).length, 3);
  assert.equal(uncertainSummary(meta).find((s) => s.path === "contract.price")?.label, "계약 금액");
});

test("bbox percentage and text highlight splitting", () => {
  const box = percentBox([50, 100, 150, 140], 500, 200);
  assert.deepEqual(box, { left: "10%", top: "50%", width: "20%", height: "20%" });
  assert.equal(percentBox([1, 2, 3, 4], null, 100), null);
  assert.equal(percentBox(null, 100, 100), null);
  const parts = splitHighlight("계약 금액: 1,000,000원", 7, 16);
  assert.equal(parts.hit, "1,000,000");
  assert.equal(parts.before + parts.hit + parts.after, "계약 금액: 1,000,000원");
  assert.deepEqual(splitHighlight("abc", 5, 9), { before: "abc", hit: "", after: "" });
});

test("문서 카메라: 문장을 가운데로 옮기고 종이 밖은 보여 주지 않는다. 좌표가 없으면 움직이지 않는다", () => {
  const v = { w: 350, h: 400, ph: 500, scroll: 0 };
  assert.equal(cameraFor(null, 100, 100, v), null);
  assert.equal(cameraFor([0, 0, 10, 10], null, 100, v), null);
  assert.deepEqual(cameraFor([0, 0, 10, 2], 100, 100, v), { x: 0, y: 0, scale: 1.25 }); // 왼쪽 위 끝
  assert.deepEqual(cameraFor([90, 98, 100, 100], 100, 100, v), { x: -87, y: -225, scale: 1.25 }); // 오른쪽 아래 끝
  const mid = cameraFor([40, 50, 60, 52], 100, 100, v)!;
  assert.equal(mid.y, Math.round(400 * 0.42 - 0.51 * 500 * 1.25));
  assert.equal(cameraFor([40, 50, 60, 52], 100, 100, { ...v, scroll: 30 })!.y, mid.y + 30); // 보던 높이는 그대로 두고 옮긴다
});

test("근거 순서: 쪽과 글자 위치 순, 중복과 없는 쪽은 뺀다", () => {
  const e = (field: string, page: number, char_start: number) => ({ field, value: 1, page, char_start, char_end: char_start + 1, matched_text: "1", bbox: null, page_width: null, page_height: null, confidence: null });
  assert.deepEqual(evidenceSteps([e("contract.price", 2, 1), e("business.name", 1, 9), e("contract.signed_on", 1, 3), e("contract.price", 1, 20), e("payment.method", 7, 0)], [1, 2]).map((x) => x.field),
    ["contract.signed_on", "business.name", "contract.price"]);
});
test("돌아간 쪽의 칸을 바로 세운 방향으로 옮긴다", () => {
  assert.deepEqual(uprightBox([525, 40, 548, 196], 594, 420, 90), { w: 420, h: 594, bbox: [40, 46, 196, 69] });
  assert.deepEqual(uprightBox([46, 224, 69, 380], 594, 420, 270), { w: 420, h: 594, bbox: [40, 46, 196, 69] });
  assert.deepEqual(uprightBox([1, 2, 3, 4], 10, 10, 0).bbox, [1, 2, 3, 4]); assert.equal(uprightBox(null, 594, 420, 90).bbox, null);
});
