// Local UI integration data only. Backend still calculates every decision and amount.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
const source = JSON.parse(readFileSync(new URL("../../backend/tests/fixtures/pass_user_a.json", import.meta.url), "utf8"));
const directory = new URL("../fixtures/", import.meta.url);
mkdirSync(directory, { recursive: true });
for (const user of ["a", "b", "c", "d"]) {
  const value = structuredClone(source);
  value.pass_id = `pass-${user}`;
  value.member = { member_id: `user-${user}`, display_name: `사용자 ${user.toUpperCase()}` };
  if (user === "b") value.payment.installment = { months: 2, paid_count: 2, next_billing_on: null };
  if (user === "c") { value.payment.method = "bank_transfer"; value.payment.installment = null; }
  if (user === "d") value.usage.used_sessions = 40;
  writeFileSync(new URL(`pass_user_${user}.json`, directory), JSON.stringify(value, null, 2) + "\n");
}
