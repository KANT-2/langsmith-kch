import test from "node:test";
import assert from "node:assert/strict";
import { fieldNote, ocrStatusInfo, percentBox, splitHighlight, uncertainFormKeys, uncertainSummary } from "./ocr-compare.ts";

test("stub/rule results are never shown as real OCR success", () => {
  assert.equal(ocrStatusInfo({ parser: "rule", ocr_status: "ocr_pending", ocr_measured: false }).isRealOcr, false);
  assert.match(ocrStatusInfo({ parser: "rule", ocr_status: "ocr_pending" }).label, /실제 OCR 미실행/);
  assert.equal(ocrStatusInfo({ parser: "rule", ocr_status: "text_layer", ocr_measured: false }).isRealOcr, false);
  assert.match(ocrStatusInfo({ parser: "rule", ocr_status: "stub_text" }).label, /실제 OCR 아님/);
  const real = ocrStatusInfo({ parser: "paddleocr", ocr_status: "recognized", ocr_measured: true, ocr_engine: "paddleocr" });
  assert.equal(real.isRealOcr, true);
  assert.match(real.label, /실제 OCR로 읽음.*paddleocr/);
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
  assert.equal(fieldNote("contract.price", meta), "문서에서 못 읽었어요 — 직접 채워 주세요");
  assert.match(fieldNote("payment.method", meta), /신뢰도/);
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
