# RelayBench Leaderboard Submissions

Submit verified multi-stage handoff evaluation bundles for review and listing on [relay.tbench.in/leaderboard](https://relay.tbench.in/leaderboard).

## 1. Run Evaluation & Seal Submission

```bash
relaybench eval --driver openrouter --chain "model-a,model-b,model-c" --trials 3 --sandbox docker --out run.json
relaybench submit-pack \
  --org "Your Org" \
  --target "Your Agent or Model Chain" \
  --input run.json \
  --weight-class open_weights \
  --repo-url https://github.com/your-org/your-repo \
  --out submissions/your-org-your-target/submission.json
```

## 2. Verify Locally

```bash
relaybench verify-submission submissions/your-org-your-target/submission.json
```

## 3. Open a Pull Request

Commit `submissions/<org>-<target>/submission.json` and open a PR against `main`. CI validates schema, leak hygiene, and SHA-256 integrity on every PR. Maintainers trigger `/run-verifier` in the isolated `--network none` Docker environment before publishing verified entries to the live leaderboard.

Need Tbench maintainers to run an official evaluation directly against your model/CLI or sponsor a custom domain suite? Open an issue using the [Official Leaderboard Run](https://github.com/Tbench-AI/relaybench/issues/new?template=leaderboard-eval.yml) or [Sponsor a Benchmark Suite](https://github.com/Tbench-AI/relaybench/issues/new?template=sponsor-suite.yml) form.
