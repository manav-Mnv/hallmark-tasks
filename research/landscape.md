# Landscape: prior art, competition, and how we differentiate

Author: Atlas. Date: 2026-12-04.

Items marked **[unverified]** come from memory or a secondary source and were
not confirmed against a primary source during this research pass.

## 1. Prior art: repository-level coding benchmarks and task factories

| Work | What it is | Relevance to us | Source |
|---|---|---|---|
| **SWE-bench** (Jimenez et al., 2023) | 2,294 task instances mined from real GitHub issues and the PRs that resolved them, across 12 Python repos. Graded by FAIL_TO_PASS and PASS_TO_PASS tests. | The origin of the F2P/P2P grading we use. Its tasks are mostly *bug fixes* taken from history, so it can be contaminated. | arXiv 2310.06770. The count is cited secondhand in arXiv 2507.11059. |
| **SWE-bench Verified** (OpenAI, Aug 2024) | A human-validated subset of 500 SWE-bench tasks. Annotators filtered out underspecified issues and unfair tests. | Shows that *spec–test alignment* is the main quality problem. Our "instruction describes every tested behaviour" gate targets it automatically. | https://openai.com/index/introducing-swe-bench-verified/ |
| **LiveCodeBench** (Jain et al., 2024) | A competition-programming benchmark that keeps collecting new problems over time to avoid contamination. | Same contamination motive. It works with standalone problems, not repositories. The organiser's explainer cited "600+ problems" **[unverified count]**. | arXiv 2403.07974 |
| **SWE-smith** (2025) | Synthesises task instances at scale by injecting bugs into a repo and keeping those that break tests. NeurIPS 2025 D&B spotlight. | Closest "factory" analogue, but it *breaks* existing code. We *add* new features. | arXiv 2504.21798. github.com/SWE-bench/SWE-smith |
| **SWE-Gym** (2024) | Training environments built from real repo issues with executable tests. | Environment packaging. Its tasks are again historical issues. | arXiv 2412.21139 |
| **R2E-Gym** (2025) | Procedurally builds executable environments from commits, using back-translated specifications and generated tests. | Generated tests plus synthetic specs is close to our "specify" stage. It is still anchored on commits that already exist. | arXiv 2504.07164 |
| **FEA-Bench** (Microsoft, ACL 2025) | Repository-level *feature implementation* tasks mined from PRs that add new components. | Feature-oriented, like ours, but mined from merged history. The feature already exists upstream, which leaks. | arXiv 2503.06680. github.com/microsoft/FEA-Bench |
| **FeatBench** (2025) | Feature-implementation benchmark from natural-language requests. | Same axis (features, not bugs). Its released data is a fixed set. | arXiv 2509.22237. HF dataset PGCodeLLM/FeatBench |
| **NoCode-bench** (2025) | Feature addition driven by documentation changes. Retitled "Doc2Feat-Bench" in its v4 revision. | Doc-driven spec. Its features come from real later releases. | arXiv 2507.18130 |
| **SWE-Dev** (2025) | Feature-driven development dataset with runnable environments. A *different* paper with the same name appears in ACL Findings 2025. Cite by arXiv id. | Feature-driven task construction for training. | arXiv 2505.16975 |
| **Terminal-Bench / Harbor** | Terminal-Bench is a benchmark of containerised agent tasks. Harbor is the task and evaluation framework it now uses: `task.toml`, `instruction.md`, `tests/test.sh`, oracle/nop agents. | Mandated output format. "Benchmarks as Software" argues for treating tasks as tested artefacts, which matches our validation gates. | arXiv 2601.11868; arXiv 2611.08417; github.com/harbor-framework/terminal-bench; github.com/laude-institute/harbor; harborframework.com; tbench.ai |

**Common gap.** Every feature benchmark above (FEA-Bench, FeatBench,
NoCode-bench, SWE-Dev) mines features that **already shipped upstream**. The
reference solution is therefore public, often in training data, and the task is
only as novel as its cut-off date. SWE-smith generates synthetically, but only
for bugs. The organiser's brief asks for something none of these does: a
*reusable factory* that proposes **features that do not exist upstream** at a
pinned commit, writes the reference code and tests, and **proves** them.

## 2. What the organisers emphasised

Source: the explainer session on 19 Nov, transcript at
`research/explainer_session_transcript.txt`.

- The judged artefact is the **factory**, not the tasks: "not about generating
  the task, but about the factory".
- A task is three things:
  - requirements, in instruction.md
  - reference code (a diff under `solution/`)
  - tests
- Validation means:
  - the original repo passes its existing tests
  - the feature tests fail without the feature
  - the feature tests pass with the reference
- Variation must be *meaningful*. Their counter-example was a marquee with
  different text.
- AI-generated reference code is allowed, but it must be proven by tests.
- Event page (hack2skill, scraped 2026-12-04):
  - Track runs 10 Nov – 20 Dec. The submission deadline is 6 Dec, 11:59 PM IST.
  - Judging weights: 25 working implementation / 25 validation / 20
    variation / 15 originality / 15 clarity.
  - Submit source, setup instructions, sample outputs, validation evidence,
    and a technical explanation. The PPT template is mandatory.

## 3. Competition: what other teams are building

Method:

- We searched GitHub for public repos referencing the hackathon, Harbor and
  click 8.5.1.
- We read the READMEs and task directory trees of about 18 repos:
  amankumar7571, Aditya5-cloud, yashikadhawral, KoderOP, Karanchhunchha,
  rohilkohli, vj-io/crucible, atulsatewal, vikas200267, somdipto,
  aravind-showcasemetech, JayDev-27, bhaskarkota-lab, Pratyush-Panda-2006,
  shwetamauryak, psp2535, samikshabagri, Yashwanth-N17.
- Counts are approximate, because some repos are works in progress.

Findings:

- **Repo choice.** Most target `pallets/click` at 8.5.1. Some use `zod` or
  `jsoncpp`, which suggests those three are the organiser-offered repos (the
  explainer mentioned "three repositories"). **[inferred]**
- **Heavily duplicated features** (teams choosing each):

  | Feature | Teams |
  |---|---|
  | mutually-exclusive / requires / conflicts constraints | ~9 |
  | command aliases | ~7 |
  | option help groups / sections | ~7 |
  | Duration type | ~7 |
  | ByteSize, Regex, JSON, Email, DelimitedList / KeyValue types | several |
  | `_FILE` env-var secrets | ~4 |
  | Choice "did you mean" | ≥2 |
  | prompt max attempts | 2 |
  | default command | — |
  | nushell completion | — |
  | long-option abbreviation | — |
  | Group remove/rename | — |
  | spinner, table formatter | — |
  | JSON help/error export | — |
  | middleware, call_on_error | — |

- Several of these were explicitly declined upstream, for example
  constraints ("see cloup"), aliases, and nushell (not_planned). See
  `feature_catalogue.md`.
- Some teams validate with a host pytest harness and have not yet run Harbor
  containers. Others report `harbor lint: 0 issues`.
- **Overlap with our recommended five:** none found in the repos we inspected
  (keyword grep for dynamic choices, skip_unchanged, CliRunner completion,
  context show_envvar, exception notes, `%(prog)s`).

**Community chatter.** Searches of LinkedIn, Reddit and X (December 2026) found
no substantive public discussion of the hackathon beyond the hack2skill page
and team repos. **[absence of evidence only]**

## 4. Upstream context that affects task design

- **Feature freeze.** Maintainer Rowlando13 wrote on issue #3180 (2026-01-02):
  "we are not accepting any features until we can clean things up with 9.0".
  - Old feature requests therefore remain unimplemented, which helps novelty.
  - We cannot claim "upstream wants this PR". We claim usefulness, citing the
    requesting issue.
- **AI-PR policy.** Maintainers close AI-generated PRs with a "rejected AI"
  label and link https://palletsprojects.com/contributing/llm-ai. Those PRs
  stay public, so some never-merged ideas have public implementations. We
  treat this as a **leakage** signal in the novelty check.
- **Moving parser.** Open PR #3924 (parser rewrite, part 2) heavily rewrites
  `core.py` and `parser.py`. Features in the parsing path would conflict with
  where upstream is heading, so we avoid them.
- **The FAQ on `main` declines colour, theme and UI features** (commit
  94ad94f).

## 5. How we differentiate

1. **Features that do not exist anywhere upstream, with evidence.**
   - Every task ships a novelty record: identifiers grepped absent at the base
     and on `main`, PR search results, and the requesting issue (if any) with
     its status.
   - Leaked ideas (public rejected PRs) are flagged, not hidden.
   - Mined-feature benchmarks (FEA-Bench, FeatBench, NoCode-bench) cannot make
     this claim.
2. **Uncrowded choices.** Our recommended five avoid the features at least 15
   other teams are submitting, and avoid ideas maintainers declined.
3. **Variation by axis, not by surface.**
   - Each task targets a different subsystem (types, file I/O, testing API,
     context/help, error rendering) and a different change shape (new
     parameter, new method, new rendering rule).
   - Difficulty spans easy to hard.
   - Variation is measured (files touched, public API delta, test count), not
     asserted. TODO(lead): pipeline metric.
4. **Validation beyond nop/oracle.** We plan six gates:
   - nop = 0.0 *with* a reward file present and no exception
   - oracle = 1.0, stable over three runs
   - each F2P test fails alone at base
   - mutation testing of the reference patch
   - spec–test alignment: every asserted behaviour is named in instruction.md
   - novelty check
   SWE-bench Verified needed human annotators to get spec–test alignment. We
   automate a first pass and report what it catches.
5. **Harbor-correct packaging.**
   - Zero lint findings except one documented `shared-verifier` ignore.
   - Pinned dependencies, offline verification, LF-safe patches on Windows
     hosts.
   - `harbor_spec.md` documents the traps we found by reading the Harbor
     source, such as an ignored `test.sh` exit code and a missing reward
     counted as 0.
6. **Re-runnable by judges without keys.** A `replay` backend serves cached
   model responses, so the full pipeline reproduces without credentials.
