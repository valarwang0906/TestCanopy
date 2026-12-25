# TestCanopy

TestCanopy is a test design skill (`test-design`) for coding agents. It builds a case tree you can prune, recommends ways to verify each behavior, and can write and run the checks you choose.

[中文](README.zh-CN.md) · [Skill](skills/test-design/SKILL.md) · [Examples](examples)

## Core principle — Analyze comprehensively. Execute selectively.

Tests based only on a diff can miss behavior that callers rely on. Running every scenario for every edit slows down development. TestCanopy separates two decisions.

- **Analyze comprehensively** within the change, feature, or service you specify. Keep rare failures, expensive checks, and scenarios that need unavailable infrastructure visible in the tree.
- **Execute selectively.** The agent chooses checks based on business impact, existing evidence, and cost. The project owner can set the scope directly and revisit deferred scenarios before release.

## How the agent checks its own work for blind spots

1. **Define expected behavior first.** The agent uses requirements, prior behavior, and actual caller usage to decide what should change and what must stay compatible. This avoids copying assumptions from the implementation into the tests.
2. **Cover individual operations and combinations.** Trace who writes, reads and releases shared state within and across features. Vary input boundaries, lifecycle order, concurrency, failures, recovery and resource limits. Merge equivalent cases and specify steps and observable outcomes.
3. **Review the impact of the change.** Recheck shared state, related operations, and other callers. Verify that tests reach the intended conditions and assertions can catch errors. Investigate failures against expectations and run evidence without weakening assertions just to pass.

When cases include operation sequences, switch between **By feature** and **Combined scenarios**. For example, follow “add item → change limit → check out” and inspect the expected outcome. Both views share case IDs, pruning and verification choices. The verification list covers all retained cases.

## Why verify at different levels?

Suppose a cart allows three units per item. **Every unit test can pass and a shopper can still buy four.** The validator rejects four, but the form sends an increment of one. If the server validates that increment without adding the three units already in the cart, the validator never sees four. Testing the validator alone misses the caller's mistake.

### What each level covers

| Test level | Main focus | Cart example |
| --- | --- | --- |
| Unit | Rules, boundaries, and error paths in one function or component. Fast feedback makes failures easy to isolate. | Accept three and reject four. |
| Single-feature integration | Combine functions or components within one feature to check arguments, data access, and error handling. | Add one unit to three. Check that the cart API reads the stored quantity, validates the total, rejects the write, and explains why. |
| Cross-feature integration | Check shared state and the order of operations across features. | After the rejected addition, query the cart and checkout APIs. Verify that the quantity and total are unchanged. |
| System | The complete system in its target configuration, including end-to-end (E2E) tests of critical journeys. | Add one through the UI, check the warning, refresh, and verify that checkout still shows three. |
| Acceptance | Business criteria and the user's ability to complete a task. | Have a business representative confirm that shoppers can understand the warning and check out with the original quantity. |

These two descriptions of integration testing refer to scope. A single feature can involve several services.

### Where functional, black-box, alpha, and beta testing fit

- **Functional testing** checks required behavior, such as enforcing the limit. **Non-functional testing** checks qualities such as response time under peak load and recovery after a dependency fails. Both can span multiple levels.
- **Black-box testing** derives cases from inputs and observable outcomes. Add an item and read the cart through the public API to check the error code and final quantity. This reveals deviations visible to callers. Internal branch coverage needs separate evidence.
- **Alpha and beta testing** are optional forms of acceptance testing, omitted by default. Alpha typically involves internal staff or invited users in a controlled environment. Beta involves representative users in their own environments, exposing device differences and compatibility issues.

**Keep higher levels lean.** Cover boundaries and failures in unit and integration tests where they are easier to isolate. Boundary tests may suffice for a limit change. If checkout is affected, a single system test can follow a rejected addition through checkout with the original quantity. Reuse that evidence for acceptance by checking that the message is clear and the total is correct.

## Choosing what to run

| Decision | Effect |
| --- | --- |
| Select recommended | Add only recommended case IDs. Keep manual picks and skip pruned cases and blocked checks. |
| Select a level or check | Select all available cases within it. A mixed checkbox means a partial selection. |
| Expand a check | Review the rationale, cost, and limits. Pick individual IDs or click the count to locate cases in the tree. |
| Prune a case with a reason | Exclude it under a business constraint. Revisit when assumptions change. |
| Leave a check unchecked | Keep its cases for later. Other checks may still cover them. |

**Recommend individual cases first, then group checks by level.** If only the limit rejection logic changed and existing evidence covers valid quantities and removal at zero, the agent can recommend just “Reject four units”. The other cases remain available. Recommendations depend on impact, risk, evidence, and cost, with no fixed quota.

Levels start collapsed. Folding keeps your choices intact. You can select different checks for one case independently, and the plan counts each case once. Pruning and restoring update the list immediately. The agent reassesses risk when it next reads your choices. Design-only reviews start with nothing selected. Only evidence of a run counts as execution.

```mermaid
flowchart LR
  A[Pocket Cart] --> B[Change quantity]
  B --> C[Upper bound]
  C --> Q1[Q1 · Reject four]
  C --> Q3[Q3 · Accept three]
  B --> D[Lower bound] --> Q2[Q2 · Remove at zero]
  U[Unit tests] -.-> Q1 & Q2 & Q3
  F[Browser] -.-> Q1 & Q3
```

## Install

Copy only [skills/test-design](skills/test-design) into your client's skills directory. Keep the folder name. For a new user installation in Codex, run these commands from the repository root. Skip this step if you already have a copy.

```sh
mkdir -p "$HOME/.agents/skills"
test ! -e "$HOME/.agents/skills/test-design" && cp -R skills/test-design "$HOME/.agents/skills/"
```

## Three ways to use TestCanopy

| Scenario | Example prompt | What happens |
| --- | --- | --- |
| Everyday development | Fix repeated additions that exceed the cart limit. Preserve checkout behavior. | In clients with automatic activation, the agent handles necessary checks during complex or regression-prone changes without requiring manual selection. Routine low-risk edits skip the skill. |
| Focused testing | `$test-design Analyze all scenarios for cart quantity changes. Add missing tests, run the recommended checks, and list coverage gaps.` | The agent reviews existing coverage within scope, fills gaps in the recommended cases, and reports results and remaining risks. |
| Pre-release review | `$test-design Analyze this change. Show the case tree and verification list. Do not run tests yet.` | The agent stops after design. Adjust the plan, then say “Write and run the selected checks and list anything unverified.” |

Selecting checks only changes the plan. Execution depends on the agent’s tools, environment, and permissions. In clients with state feedback, the agent can read the latest returned selection. Otherwise copy or export it. Text-only clients can use a numbered list.

The skill uses the language of your request for cases, tree controls, verification lists and reports, even when rendering offline. You can specify another language. Identifiers and raw evidence stay unchanged.

## Run offline

The renderer uses Python 3.10+ and the standard library. From the repository root, write each report to a fresh path.

```sh
mkdir -p output
python3 skills/test-design/scripts/render_tree.py examples/shopping-cart/tree.json output/cart.html --format html --lang en --junit examples/shopping-cart/sample.xml
python3 skills/test-design/scripts/render_tree.py examples/notification-service/tree.json output/queue.html --format html
```

Open the files in a browser. Both examples are fictional. The sample XML produces three passes, one failure and one skipped case. Select **Form feedback** to see two previously passing cases become partial. No test suite runs during import.

| Option | Purpose |
| --- | --- |
| `--format fragment` (default), `html`, `md`, `json` | Embedded view, standalone page, Markdown or reusable data |
| `--lang zh` or `--lang en` | When run directly, the script defaults to Simplified Chinese. This option affects only HTML controls and Markdown labels |
| `--lang fr --labels fr.json` | For other languages, supply a copy of `skills/test-design/assets/en.json` with only the values translated |
| `--selection file.json` | Apply exported choices to the matching tree |
| `--previous old.json` | Compare a revised input with a previous tree, including applied choices |
| `--results runs.json` or `--junit report.xml` | Attach run evidence, such as pytest or JUnit-style test reports |
| `--adjust` | Read an array of exclusions or restorations on standard input |

For working commands and input fields see [the guide](examples/README.md). A case passes only when every required and selected check passes. A recorded failure takes precedence. Coverage counts unique cases. Review changed dependencies and test environments even when IDs match.

## Privacy

All data stays in the generated document, including folded details and excluded cases. The renderer uses no network services. An embedded client may share selections and reasons with the agent. Replace credentials, personal data, internal identifiers, paths and logs before generating or sharing anything. Only open trusted HTML. Use the JSON format for data exchange.

## Development

The checks use Python and Node.js 22 with jsdom as a development-only dependency. Run from a clean checkout.

```sh
python3 -B -m unittest discover -s tests
npm install --ignore-scripts --no-save --no-audit --no-fund --package-lock=false jsdom@26.1.0
node --test tests/interactions.cjs
```

[MIT](LICENSE)
