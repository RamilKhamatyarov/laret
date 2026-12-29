# Tasks

## 1. Candidate

- [ ] 1.1 Implement and isolate the unbounded launch placement candidate for both programmatic overloads. Verify that every successful task executes exactly once, out-of-order completion still yields ordered results, and calls from Default and non-Default contexts complete. Preserve the existing empty-input and invalid-limit checks.
- [ ] 1.2 Verify sibling failure, cancellation during and after submission, and absence of a successful result on cancellation using deterministic coordination. Run the existing bounded and process-dispatch tests unchanged; inspect the patch to confirm that the bounded pool and benchmark workload are untouched.

## 2. Paired Evaluation

- [ ] 2.1 Add an opt-in candidate mode to the paired experiment with recorded patch identity and the unbounded primary case. Test that the default bounded mode retains its patch, primary case, workload, and artifacts, and that mismatched build identity or a missing workload cell is rejected.
- [ ] 2.2 Verify synthetic paired cases for repeatable improvement, a primary gain inside noise, a protected regression, and unresolved variability at the cap. Assert that diagnostic measurements cannot affect the verdict and that performance results do not fail the correctness gate.
- [ ] 2.3 Collect the two matched Linux A/A and A/B trials for both runtimes, both task counts, and all three job limits. Publish raw observations, provenance, diagnostic overhead and profile availability, and verify that the verdict independently reproduces and the experiment checkout returns to baseline.

## 3. Disposition

- [ ] 3.1 Record the measured result under parent task 2.4. Retain the candidate only on a qualifying verdict and passing full JVM, lint, and native smoke checks; otherwise preserve the baseline and record the reason. Verify that no older benchmark result or unrelated task status changes.
