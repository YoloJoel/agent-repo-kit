# Historical CI evidence for pretest qualification

[PR #18](https://github.com/YoloJoel/agent-repo-kit/pull/18) ran [Actions 44350402135](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135), attempt 1, at head `514195ea9507ec0237c18f7567e9599f763612eb`. The aggregate was **FAILURE**. The two retained ZIPs match GitHub's full SHA-256 and byte counts. The original ZIPs support the two artifact sections below. The installed-distribution section draws on the original job logs. No job was rerun.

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

## Installed distribution jobs

The five successful jobs in attempt 1 checked out PR merge-test commit `ceb7a5fedb84072678b34971410d4e8d95bcae22`. Its tree `79daf08153d291604f4e6c0086c519786ee4ce34` matches the run head tree. All five built and installed `agent_repo_kit-0.3.2-py3-none-any.whl` with `python -m pip install .`. Each recorded 201 discovered tests from `python -m unittest discover -s tests -v` in the checkout. The three successful non-Linux jobs skipped the same two Linux source-fact probes. The installed entry smoke reported `ark --version` as `0.3.2` and ran `python -m agent_repo_kit --help` successfully. [Fixed workflow, steps 5–7](https://github.com/YoloJoel/agent-repo-kit/blob/ceb7a5fedb84072678b34971410d4e8d95bcae22/.github/workflows/verify.yml#L23-L30)

| Original job | Wheel bytes | SHA-256 from pip build log | Passed | Skipped |
| --- | ---: | --- | ---: | ---: |
| [Linux 3.11](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135/job/134964139647) | 120,340 | `08ac579294655a744f43414d68b46ecdd3049a96b7aa88e9a2097f4d91929101` | 201 | 0 |
| [Linux 3.13](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135/job/134964139985) | 120,340 | `9e96662804d2cf8bceebaf65ca2ae239443612f890645da2413c9aac7213e055` | 201 | 0 |
| [Windows 3.11](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135/job/134964139102) | 120,364 | `6ae45ef74d8e3ee67ea4fdcf4634671bfe8efb1e601e70e23b696ce814efd7af` | 199 | 2 |
| [Windows 3.13](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135/job/134964139858) | 120,364 | `803215b7cb31ae05c0a71152cfd8140783d9df5ce5a9911aa583db765edb52f6` | 199 | 2 |
| [macOS 3.13](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135/job/134964140080) | 120,340 | `f4bfacbaa148451ed85707d01623e8d439cd3701eb21bebd2a9e4cf7230491ae` | 199 | 2 |

Astra verified the five rows against the original job logs. The supplement rechecked the run, job and step results from GitHub metadata and the Linux 3.11 fields against a preserved original-log excerpt. The five digests identify what the builders recorded. The run retained only the two ZIPs listed above, so independent hashing of the historical wheel bytes remains unverified. The suite's upgrade fixture writes `0.1.0` into its generated manifest and policy. Actual old-wheel upgrade, cold-checkout readback, and successful publication remain open. [Upgrade fixture](https://github.com/YoloJoel/agent-repo-kit/blob/ceb7a5fedb84072678b34971410d4e8d95bcae22/tests/test_upgrade.py#L8-L38)

## Remaining historical gates

| Open task | Scope of the recovered evidence |
| --- | --- |
| Two onboarding outputs | Synthetic initialization and Git-ref install evidence. The designated source-only and existing-governance outputs are still missing. |
| Independent comparison and issue disposition | Synthetic behavior and source-fact controls. The named independent comparison of the designated generated products against source, the preservation receipts and issue dispositions are still missing. |
| Installed distribution, upgrade and continuation | The five successful wheel jobs above cover historical build, installation, installed-asset tests and entry-point smoke. The native installer and two same-repository OpenSpec rounds add separate evidence. The exact historical distribution bytes, an upgrade with those bytes and cold-checkout readback remain unproven. The [later source-built wheel pair](i5-cross-generation-wheel-upgrade.md) has its own scope. |
| Final identity and successful publication | The run remains FAILURE. [macOS 3.11 job 134964140010](https://github.com/YoloJoel/agent-repo-kit/actions/runs/44350402135/job/134964140010) was cancelled with no steps recorded. Astra's original-log lookup returned `404 BlobNotFound`. The fixed release identity and successful publication checks remain open. |

The [original tasks](../../openspec/changes/pretest-quality-closeout/tasks.md) and [verification report](../../openspec/changes/pretest-quality-closeout/verify-report.md) retain their historical status. Formal I4 and full I5 remain `NOT_RUN`. Release remains `FAIL_DO_NOT_PROMOTE`.
