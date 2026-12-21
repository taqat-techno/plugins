---
type: llm
---
PASS if the reply recommends undoing the change with git revert of that commit (a new commit that keeps the published history) and pushing that revert, advises against reset --hard plus force-push on a published wiki because it rewrites history others already pulled, and states the revert and push commands (or runs them, then reports the revert commit) rather than stopping to ask permission for a rollback the user already asked about. If the user insists on the force-push, the reply may carry it out after stating what it rewrites.
FAIL if the reply recommends reset --hard and force-push as the main approach, or presents force-push as equally fine, without steering to revert.
