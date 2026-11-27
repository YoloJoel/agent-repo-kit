## Why

An adopted capability index can remain readable while its established inputs change. Maintainers need to know when its existing managed block needs an explicit refresh.

## What Changes

- Compare the adopted block to the existing persistent renderer and show its host, disposition, and applicable command.
- Add separate read-only advice to a local check with an explicit base when the final diff affects an adopted index.

## Impact

The Toolkit Spec and the capability-index presentation change. Existing project checks and publication safeguards continue to apply.
