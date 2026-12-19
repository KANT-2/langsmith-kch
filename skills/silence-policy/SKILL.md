---
name: silence-policy
description: Decide whether an authorized promise event needs action, silence or further confirmation. Use before preparing any user-facing artifact.
---

# Personal silence policy

Use the host's authorized, verified facts and Personal policy decision tool. Do
not treat raw messages or model-generated fields as verified evidence.

1. Reject unauthorized access before classification or tool invocation.
2. Process verified corrections ahead of duplicates; preserve earlier history
   and request invalidation of obsolete approvals. Hold ambiguous ordering.
3. Silence identical facts for the same owner, promise and event kind. Never
   silence a distinct promise or event type solely because its text is similar.
4. Respect confirmed reminder settings, cycle-specific refusal, planned response,
   and completed promises. Tone changes do not reopen a declined cycle.
5. Use KST and the agreed due date; unconfirmed claims never change balances,
   interest, due dates or confirmation status.
6. HOLD returns a checklist and no artifact. SILENT returns no new artifact or
   card; a record may be retained by the host. ACTION only proposes an artifact
   for approval, never sends it. Never call an external transport.
7. Use stated goals and tones only. Return the tool's plan, not a new decision.

The host rechecks snapshot versions and authorization before any write.
