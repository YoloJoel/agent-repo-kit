# Diagnostic acceptance plan

Implementation and acceptance below are prospective. The frozen red evidence for this design is the paired #84 installed replay linked in the proposal. Use the same no-remote synthetic layout, with `--path adr=architecture/decisions`, an Accepted `0001-local-state.md`, an existing native OpenSpec configuration, identical non-ADR files and a real mapped worker. Complete the common missing requirement mapping as a separate step. Preserve the different wheel scaffold and Skill health results. Build the eventual candidate's wheel and Skill from its approved revision and use isolated venvs and a verified native OpenSpec 2.0.0. No live model is needed.

Run installed wheel setup, the installed Skill setup and health output, vendored `doctor`, `spec validate`, `verify --phase structure` and `check --base <actual-comparison>`. Repeat key operations in a no-cache cold clone of the synthetic repo. Compare before and after statuses, exit codes, independent findings, file hashes and raw worker evidence; the accepted differences are limited to the new diagnostic detail and guidance.

| Case | Expected result |
| --- | --- |
| No ADR, valid four-heading ADR or file outside the current numeric mapped scan | No new `adr-structure`; scan boundaries and unaffected outcome unchanged |
| Two numbered files with different missing subsets | One existing failure per affected path, with that file's ordered absent literals only. Use a mapped nondefault root and check the path in JSON and human-readable output |
| Existing literal-match edge cases such as prefix or fenced text | Preserve the baseline predicate and outcome. The missing list reflects the same predicate, with no semantic reinterpretation |
| Wheel scaffold and Skill scaffold followed by health, including repeat setup and no-cache cold read | Setup/file bytes unchanged. The Skill still reports health failure for the short ADR. Each original consumer-facing blocker includes path, absent headings and action |
| Candidate supplies an `adr-structure` format rule or other self-declaration, or selects an existing Git ref via `--base` | The genuine structural blocker retains its prior severity and status. No new fields are required in consumer policy and no exception is granted |
| Invalid/missing status, duplicate number, dangling/self successor | Existing relationship codes and exit behavior remain visible with the existing layout blocker where applicable |
| Edit an Accepted original on the assessed comparison in an otherwise structurally valid fixture | Existing Accepted-body protection remains effective. Also put a valid successor beside a short historical original and verify that the old structure blocker remains and its guidance does not imply a fix |
| Same real required worker runs red and green independently of the ADR format | Record real failure and recovery with actual logs. Also exercise valid-ADR local delivery/verification so applicable worker failure continues to block, and the original short-ADR structural gate still blocks at the same phase |
| Common missing mapping before confirmation, and native OpenSpec strict after confirmation | Missing mapping remains distinct. Native Spec/Change validation reports its own result and does not satisfy ADR structure or business execution |

Check that guidance does not suggest reordering or moving an Accepted document, adding a successor as a bypass, or overriding the gate via configuration. Use normal native and installed entry points. Keep historical ADRs, verification reports and official evaluation inputs out of the fixture.
