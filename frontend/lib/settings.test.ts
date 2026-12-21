import test from "node:test";
import assert from "node:assert/strict";
import { clockLabel, formProblem, hhmm, limitLabel, quietLabel, sameForm, toForm } from "./settings.ts";
import type { PersonalProfile } from "./api.ts";

test("normalizes server times and labels them in Korean", () => {
  assert.equal(hhmm("21:00:00"), "21:00");
  assert.equal(hhmm("8:30"), "08:30");
  assert.equal(hhmm(undefined), "");
  assert.equal(clockLabel("21:00:00"), "밤 9시");
  assert.equal(clockLabel("08:30"), "아침 8시 30분");
  assert.equal(clockLabel("00:00"), "새벽 12시");
  assert.equal(quietLabel({ enabled: false, start: "21:00", end: "09:00" }), "꺼 둠");
  assert.equal(limitLabel(0), "위험 알림만");
});

test("blocks equal quiet-hour ends and out-of-range limits; compares forms", () => {
  const p = { default_tone: null, quiet_hours: { enabled: true, start: "21:00:00", end: "09:00:00" }, daily_notification_limit: 1 } as PersonalProfile;
  const f = toForm(p);
  assert.equal(formProblem(f), null);
  assert.equal(formProblem({ ...f, quiet: { enabled: true, start: "22:00", end: "22:00" } }), "조용한 시간의 시작과 끝이 같을 수 없어요.");
  assert.equal(formProblem({ ...f, quiet: { enabled: false, start: "22:00", end: "22:00" } }), null);
  assert.ok(formProblem({ ...f, limit: 11 }));
  assert.ok(sameForm(f, { ...f, quiet: { ...f.quiet, start: "21:00:00" } }));
  assert.ok(!sameForm(f, { ...f, tone: "warm" }));
});
