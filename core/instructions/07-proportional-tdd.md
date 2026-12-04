## Proportional Test-Driven Development

- Use the repository's own test stack and policy.
- For a reproducible bug or a requirement with a precise observable outcome, write the failing test first. For other non-trivial logic, leave the smallest regression check that would fail if the behavior broke.
- Write one test per requested rule and one per existing behavior you touched. Choose cases by equivalence classes and boundaries, and do not prove the same behavior twice at different levels.
- Documentation, configuration, mechanical refactors, and generated code need no test; say so in a line.
- Do not weaken, skip, or delete a test to get green without saying so.
