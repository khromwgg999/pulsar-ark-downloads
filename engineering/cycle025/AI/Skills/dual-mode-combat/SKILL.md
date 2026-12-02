# Manual and automatic combat
- One authoritative ruleset per encounter. AI proposes the same actions a human may issue; no bonus damage, fabricated resources or separate auto-resolve result.
- Space: bounded explicit auto requests (1–8 turns); fixed request ID, revision, policy and persisted receipt; stop at terminal state. Manual may resume at returned revision. No background job or offline space progression.
- RTS: persisted manual/assist/auto mode. Legacy default manual. Assist only orders idle mobile units; no credit spending or order replacement. Auto may build, train and repair at normal costs. Human command budget includes mode changes. Server scheduler advances; settlement stays in the existing transaction.
- Never target unseen enemies. Never accept damage, ownership, rewards or tick progression from clients. Test manual/auto equivalence, stale requests, retry, rollback, restore, terminal reward and conquest.
- Keep android territory caps, 300-system minimum, 100 human slots and safe 30–60-day galaxy lifecycle unchanged. Validate Godot previews on a real runtime before release.
