#!/usr/bin/env python3
"""Isolated candidate only, not a frozen contract or production edit."""
from pathlib import Path

p = Path("crates/prototype/src/domains/tasks/scheduler.rs")
s = p.read_text()
i = s.index("    pub fn record_control_cost(")
j = s.index("    pub fn active(", i)
block = s[i:j]
old = """        if self.cpus[cpu].spent > CPU_BUDGET_NS
            || self.cpus[cpu].control_spent > CONTROL_BUDGET_NS
            || finished > end
        {
"""
new = """        let overrun = self.cpus[cpu].spent > CPU_BUDGET_NS
            || self.cpus[cpu].control_spent > CONTROL_BUDGET_NS
            || finished > end;
        // Preserve the same conservative occupied-window debit used by
        // complete_control; this does not authorize any replacement work.
        let charged_through = finished.saturating_sub(1).max(started);
        let carry_failed = charged_through >= end
            && self
                .carry_control_completion(cpu, actual, charged_through)
                .is_err();
        if overrun || carry_failed {
"""
assert block.count(old) == 1, "expected exact preimage once"
p.write_text(s[:i] + block.replace(old, new) + s[j:])
