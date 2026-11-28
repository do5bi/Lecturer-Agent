# Contributing

## Local branches

| Branch | Purpose |
| --- | --- |
| `main` | Stable releases |
| `develop` | Shared integration |
| `feature/module-1-lecturer` | Lecturer Management |
| `feature/module-2-student` | Student Learning |
| `feature/module-3-ai-agent` | AI Agent & Intelligence |
| `feature/module-4-analytics` | Learning Analytics & Monitoring |

After publication is approved, use reviewed pull requests from feature branches into `develop` and from `develop` into `main` for releases. Coordinate shared schema and contract changes with the affected module owners. Keep direct pushes and history rewrites off the shared branches.

Use the runtime versions and lockfiles in this repository. Commit manifest and lockfile changes together. Run the checks in the README and list any checks that could not run.

Use fictional academic fixtures. Before staging, inspect the diff and keep credentials, local databases, private records, and uploaded documents out of Git. Put local runtime data under `.local/`. Keep third-party code and generated outputs out of the repository. The ignore rules provide a local safeguard. The team should enable branch protections, review, and secret scanning when publishing the repository.
