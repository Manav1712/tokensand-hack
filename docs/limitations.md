# Known Limitations

1. **Static analysis only.** Skill Warden does not execute skills in a sandbox or observe runtime agent behavior. Docker detonation (`--detonate`, `doctor --docker`) is explicitly deferred and fails closed with `detonation_unavailable`.
2. **Static safeguard semantics.** Detecting an explicit confirmation instruction in `SKILL.md` does not prove that a given LLM agent runtime will actually ask the user for confirmation at execution time.
3. **Language and pattern scope.** Deterministic instruction extraction (`instructions.py`) currently covers English instructions for Git push, publication, file/resource deletion, and explicit read-only/sensitive-data restrictions. Paraphrased or non-English instructions may classify as `unknown`.
4. **Dynamic references.** Runtime-computed paths (such as `scripts/${TARGET}.sh` or `importlib.import_module(var)`) are reported explicitly as `dynamic` rather than resolved.
5. **External skill lockfiles and submodules.** When a PR modifies a Git submodule or an external lockfile (`skills-lock.json`, `apm.lock`) without committed skill bytes, Skill Warden reports an unsupported change rather than fetching remote packages automatically.
6. **Optional LLM review.** Model-based diff explanations are non-deterministic and labeled `model_interpretation`; they never override deterministic findings or grant approvals.
