# 1. Ports and adapters, mirroring the reference CMS

- **Status:** accepted
- **Context:** Reviewers expect clean architecture, and the team's reference project (a Node CMS) uses
  `domain / app / i12e / root / core` with capability-segregated ports and constructor injection.
- **Decision:** Use the same layering in both apps (Python server, TypeScript client).
  - Ports are `typing.Protocol`s (one per file) owned by the feature that needs them.
  - Adapters are named after their technology.
  - `root/container.py` is the only place that knows concrete classes.
  - Layer rules are enforced by tools (`import-linter`, `eslint-plugin-boundaries`), not by convention.
- **Seams only where something varies.** This follows the reference project's own rule. The PnP
  solver has no port; reference scenes, matchers, geocoders, stores and runners do, because each has
  a second implementation (a fake, the synthetic city, another provider).
- **Consequence:** the cascade runs fully against fakes in unit tests, and demo mode is a different
  composition root, not `if demo:` branches inside the logic.
