## Why

A project may configure an existing Markdown entrance and register the same file as an exact input of a native documentation check. The check can read that path internally, so checking command arguments alone leaves the native input exposed to an explicit index refresh.

## What changes

- Protect the exact paths registered by the existing `also_on_paths` routing from index writes.
- Check the worktree, index and committed policy before publishing a generated block.
- Keep preview read-only and preserve repeatable refresh on a separate qualifying entrance.

## Impact

This changes the consumer capability-index write boundary. Project diff routing, verification credits, native rules and downstream delivery evidence keep their existing authority.
