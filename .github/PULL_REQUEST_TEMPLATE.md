## What and why

<!-- Link the reviewed specification or issue and describe the user outcome. -->

## Boundaries

<!-- List explicit non-goals and compatibility impact. -->

## Verification

- [ ] Failing test was added before the implementation.
- [ ] `uv run pytest`
- [ ] Ruff and both strict Mypy checks
- [ ] `pnpm lint && pnpm test && pnpm build`
- [ ] Playwright for affected UI flows
- [ ] Compose config/smoke for deployment changes

## Evaluation and safety

- [ ] No private data or secrets were committed.
- [ ] Cost `unknown`, Critical Rule, and `uncertain` semantics remain explicit.
- [ ] Logs/SSE contain no images, complete prompts, tokens, or complete responses.

## Documentation

- [ ] README/API/environment/deployment docs updated where applicable.
- [ ] CHANGELOG updated for user-visible behavior.
- [ ] Methodology or ADR updated for semantic/architectural changes.

## UI evidence

<!-- Attach desktop/mobile screenshots and describe intentional deviations from the design baseline. -->
