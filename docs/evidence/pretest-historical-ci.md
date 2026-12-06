# Historical CI evidence for pretest qualification

[PR #18](https://github.com/YoloJoel/agent-repo-kit/pull/18) ran [Actions 44350402135](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135), attempt 1, at head `514195ea9507ec0237c18f7567e9599f763612eb`. The aggregate was **FAILURE**. The two retained ZIPs match GitHub's full SHA-256 and byte counts. The evidence below was read from those original files. No job was rerun.

| Artifact | Producing job | ZIP bytes and SHA-256 |
| --- | --- | --- |
| `14446919161` `native-openspec-qualification` | [134964139726, success](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135/job/134964139726) | 5,570 bytes, `f6e82d008738bc43b64fa46b81a87cbbffe6e3bf7e492a7b067da7fbd81e443e` |
| `14446469750` `native-behavior-probes` | [134964139674, success](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135/job/134964139674) | 9,480 bytes, `94fe18248030b41efe046fad1ac665a093c4f8c6f58a983cd844653884b60ed4` |

## Native OpenSpec continuation

`openspec-qualification.json` records Python 3.11.18 and OpenSpec 2.0.0. One empty synthetic event-journal repository was initialized with the Kit helper and native OpenSpec, with no remote and no consumer CI. All 19 recorded subprocesses exited 0. With prefix `npx --yes @fission-ai/openspec@2.0.0`, the actual commands for each of `add-event-journal` and `list-event-identities` were `new change <name> --json`, `instructions proposal --change <name> --json`, `validate <name> --strict` and `archive <name> --yes --json`. Both archive replies recorded a spec update with one added requirement.

| Step in that repository | Kit report and run ID |
| --- | --- |
| First delivery, `add-event-journal` | PASS, `20261118T164310-24a34963` |
| First archive readback | PASS, `20261118T164312-ffd03cb6` |
| Ready for `list-event-identities` | PASS, `20261118T164314-2a5e3291` |
| Second delivery | Regression and acceptance PASS, `20261118T164314-4ca11a6e` |
| Second delivery with mutated original behavior | Regression FAIL, acceptance PASS, overall FAIL, `20261118T164315-46970957` |
| Second delivery after restore | Regression and acceptance PASS, `20261118T164315-ca1e4e76` |

These are Kit API report statuses and run IDs. After the second archive, the recorded local check reported PASS with business checks executed. Both rounds used the same working repository, including first-archive readback. The report provides no cold-checkout or old-wheel upgrade receipt. The producing job also shows successful Linux Claude manifest validation and Skill installs from checkout and remote Git ref. The lifecycle harness itself initialized with the helper and called the Kit API.

## Behavior and source-fact controls

`behavior-probes/qualification.json` records Linux Kit 0.3.2 and overall PASS. Before each baseline, mutation and restore check, the builds used `cc probe.c -o probe`, `c++ probe.cpp -o probe` and `javac Probe.java`, all exit 0. The runners were `./probe` for C and C++ and `java -cp . Probe` for Java. Executable return codes in order were C `0/-6/0`, C++ `0/-6/0` and Java `0/1/0`. Python ran six relay tests with `python -m unittest discover -s tests -v` and returned `0/1/0`. Each stack recorded baseline PASS, detected mutation and restored PASS.

`source-facts/source-facts.json` records PASS with no mismatches for its synthetic control-hub probe. Original, changed-rule and restored `make test` commands each exited 0. The probe observed that the original suite passed even with the wrong rule. This bounds what those original tests establish.

## Remaining historical gates

| Open task | Scope of the recovered evidence |
| --- | --- |
| Two onboarding outputs | Synthetic initialization and Git-ref install evidence. The designated source-only and existing-governance outputs are still missing. |
| Independent comparison and issue disposition | Synthetic behavior and source-fact controls. The named independent comparison of the designated generated products against source, the preservation receipts and issue dispositions are still missing. |
| Installed distribution, upgrade and continuation | [Linux 3.11 wheel job 134964139647](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135/job/134964139647) succeeded for distribution install, installed-asset tests and entry-point smoke. The PR merge-test checkout `ceb7a5fedb84072678b34971410d4e8d95bcae22` has tree `79daf08153d291604f4e6c0086c519786ee4ce34`, identical to the run head tree. The native installer and two same-repository OpenSpec rounds add separate evidence. The exact historical distribution bytes, an upgrade with those bytes and cold-checkout readback remain unproven. The [later source-built wheel pair](i5-cross-generation-wheel-upgrade.md) has its own scope. |
| Final identity and successful publication | The run remains FAILURE. [macOS 3.11 job 134964140010](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135/job/134964140010) was cancelled with no steps recorded. The fixed release identity and successful publication checks remain open. |

The [original tasks](../../openspec/changes/pretest-quality-closeout/tasks.md) and [verification report](../../openspec/changes/pretest-quality-closeout/verify-report.md) retain their historical status. Release remains `FAIL_DO_NOT_PROMOTE`.
