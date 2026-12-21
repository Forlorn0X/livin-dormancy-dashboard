# GitHub Push and Deployment Implementation Plan

**Project:** Livin' by Mandiri Dormancy Dashboard (Billions Mini Case Competition 2026)  
**Local Repository Path:** `C:\Users\picol\livin-dormancy-dashboard`  
**Target Branch:** `main`  
**Current Version:** `v1.2.0`  
**Confidentiality Requirement:** Create and keep the GitHub repository **PRIVATE** until competition rules permit public publishing.

---

## 1. Current Local State and Change Logs

All build history, verification records, and release notes are already saved inside `C:\Users\picol\livin-dormancy-dashboard`:

| File | Purpose |
|---|---|
| `BUILD_LOG.md` | Chronological log of all 14 build steps, verification outcomes, and ordered commit breakdown |
| `CHANGELOG.md` | Keep-a-Changelog release history (`1.0.0`, `1.1.0`, `1.2.0`) |
| `docs/SOURCES.md` | Complete provenance register (`Official`, `External`, `Derived`, `Team Estimate`) |
| `docs/CODING_RUBRIC.md` | Mutually exclusive `C1`-`C12` coding rules for the 623 Google Play reviews |
| `.github/workflows/ci.yml` | Cross-OS CI workflow (`ubuntu-latest` + `windows-latest`) and gated GitHub Pages deploy |
| `.gitattributes` | Enforces LF line endings on `data/summary_metrics.json` and `dashboard/livin_dormancy_dashboard.html` |

### Local Repository Snapshot
- **Branch:** `main` (clean working tree, zero untracked files).
- **Remote:** None configured (`git remote -v` is empty). Nothing has been pushed.
- **Git identity configured locally:** `user.name = Forlorn0X`, `user.email = 369049787+Forlorn0X@users.noreply.github.com`.
- **Commit history:** 11 ordered, self-contained commits starting from `c632d2a`.
- **Repo size:** Lightweight static assets only (largest files are `dashboard/livin_dormancy_dashboard.pdf` at ~244 KB and `dashboard/livin_dormancy_dashboard.html` at ~169 KB). Git LFS is not required.
- **Secrets and raw binaries:** Zero API keys, zero credentials, zero external CDNs, and zero raw competition binaries are committed.

---

## 2. Phase 1: Pre-Push Verification (Local)

Run these checks from `C:\Users\picol\livin-dormancy-dashboard` before attaching a remote.

### 2.1 Verify Working Tree, Branch, and Commit History

```powershell
Set-Location 'C:\Users\picol\livin-dormancy-dashboard'
git status --short
git branch -a
git remote -v
git log --reverse --oneline
```

Expected result:
- `git status --short` prints nothing (clean tree).
- Current branch is `* main`.
- `git remote -v` is empty.
- All ordered commits appear cleanly in sequence.

### 2.2 Run Data Gates, Cross-OS Drift Check, and Test Suite

```powershell
python build.py --check-only
$env:RUNNER_TEMP = [System.IO.Path]::GetTempPath()
python -c "import os, pathlib, subprocess, sys; tmp = pathlib.Path(os.environ['RUNNER_TEMP']); subprocess.run([sys.executable, 'build.py', '--out-html', str(tmp / 'dashboard.html'), '--out-summary', str(tmp / 'summary.json')], check=True); pairs = [('data/summary_metrics.json', tmp / 'summary.json'), ('dashboard/livin_dormancy_dashboard.html', tmp / 'dashboard.html')]; [sys.exit(f'{a} is stale; re-run: python build.py') for a, b in pairs if pathlib.Path(a).read_bytes() != b.read_bytes()]; print('Drift check passed (0 bytes diff)')"
python -m pytest tests -v
```

Expected result:
- `ALL GATES PASSED: 623 rows (309 neg) | Layers: Gate 55.0% / Wall 28.2% / Void 16.8% | Cost model: Rp1.86T (3.4% FY24 profit)`
- `Drift check passed (0 bytes diff)`
- `19 passed` locally (`11` data/gate tests in `tests/test_build.py` + `8` Playwright browser tests in `tests/test_interactive_deck.py`).

### 2.3 Privacy and Path Check Before Push

- Runtime artifacts (`build.py`, `index.html`, `dashboard/livin_dormancy_dashboard.html`, `data/*.json`, `data/*.csv`, `.github/workflows/ci.yml`) contain **zero** local machine usernames or raw drive paths.
- Three documentation/helper files reference local Windows paths for provenance (`BUILD_LOG.md`, `docs/SOURCES.md` line 3, and `scripts/export_coding.py` lines 1 and 15). These are acceptable for a **private** repository; review and sanitize them if you make the repository public later.
- Confirm git author identity matches your team policy. If pushing under an organization policy requiring a different committer identity for future commits, update local config before creating new commits:

```powershell
git config user.name "<Dev Name>"
git config user.email "<dev@company.com>"
```

---

## 3. Phase 2: Create the Private GitHub Repository

Choose either the GitHub Web UI or GitHub CLI (`gh`).

### Option A: GitHub Web UI
1. Open GitHub and click **New repository**.
2. Set Repository name to `livin-dormancy-dashboard` (under the target owner or organization).
3. Select **Private**.
4. Leave **Add a README file**, **Add .gitignore**, and **Choose a license** all **unchecked** (the local repo already contains them).
5. Click **Create repository** and copy the HTTPS or SSH URL.

### Option B: GitHub CLI

```powershell
gh repo create <OWNER-OR-ORG>/livin-dormancy-dashboard --private --description "Auditable zero-CDN interactive dormancy diagnosis dashboard for Livin' by Mandiri (Billions Mini Case 2026)"
```

### Recommended Repository Settings (Immediately After Creation)
1. **Default branch:** Confirm `main`.
2. **Branch protection (Settings -> Branches -> Add rule for `main`):**
   - Enable **Require a pull request before merging** (for post-initial-push changes).
   - Enable **Require status checks to pass before merging** and select both CI jobs once the first run finishes:
     - `ubuntu-latest / Python 3.12`
     - `windows-latest / Python 3.12`
   - Keep **Allow force pushes** disabled.
3. **Pages deploy safety check (Settings -> Secrets and variables -> Actions -> Variables):**
   - Verify `ENABLE_PAGES_DEPLOY` is **NOT set** (or set to `false`) while the repository is private.

---

## 4. Phase 3: Push Code to GitHub

### Option A: Push Full Ordered History to `main` (Recommended)

Local `main` already groups the work into 11 clean commits in logical order (config -> data -> gates -> dashboard -> docs/CI -> LF fix -> interactive deck v1.1 -> v1.1 previews -> full-viewport layout v1.2 -> v1.2 previews -> Windows CI fix & push plan).

```powershell
Set-Location 'C:\Users\picol\livin-dormancy-dashboard'
git remote add origin https://github.com/<OWNER-OR-ORG>/livin-dormancy-dashboard.git
git remote -v
git push -u origin main
```

### Option B: Staged Layer-by-Layer Push (If Reviewing Incrementally)

If your team prefers verifying or reviewing the repository in stages, push commit milestones sequentially to `main`:

```powershell
git remote add origin https://github.com/<OWNER-OR-ORG>/livin-dormancy-dashboard.git

# Stage 1: Config, coding rubric, sources, and audited data layer (Commits 1-2)
git push origin b75e833:refs/heads/main

# Stage 2: Build pipeline, validation gates, dashboard, PDF, previews, CI, and LF fix (Commits 3-6)
git push origin 3fff7a1:refs/heads/main

# Stage 3: Interactive Deck Mode v1.1.0 + Playwright suite + previews (Commits 7-8)
git push origin 9be0079:refs/heads/main

# Stage 4: Full-viewport two-pane layout v1.2.0 + Windows CI fix + push plan (Commits 9-11)
git push -u origin main
```

### Tag Release `v1.2.0` (After CI Passes)

```powershell
git tag -a v1.2.0 -m "Release v1.2.0: full-viewport interactive dashboard, 19 passing tests, 4-page PDF"
git push origin v1.2.0
```

---

## 5. Phase 4: Post-Push CI Verification

Open the **Actions** tab on GitHub and inspect the `CI` workflow triggered by the push to `main`.

### Expected Job Outcomes
1. **`checks` -> `ubuntu-latest / Python 3.12`: PASS**
   - Installs `pandas` and `pytest` from `requirements.txt`.
   - Runs `python build.py --check-only` (all 8 data & financial reconciliation gates pass).
   - Runs byte-for-byte staleness check on `data/summary_metrics.json` and `dashboard/livin_dormancy_dashboard.html` (`0` bytes diff).
   - Runs `python -m pytest tests -q` (11 tests in `tests/test_build.py` pass; `tests/test_interactive_deck.py` skips cleanly because Playwright is not installed in CI).
2. **`checks` -> `windows-latest / Python 3.12`: PASS**
   - Same 4 checks verified on Windows with LF line-ending parity enforced by `.gitattributes`.
3. **`pages` -> `Deploy dashboard to GitHub Pages`: SKIPPED (Expected)**
   - Skipped automatically because `vars.ENABLE_PAGES_DEPLOY` is not `'true'`.

### Common Troubleshooting
| Symptom in CI | Root Cause | Fix |
|---|---|---|
| `dashboard/livin_dormancy_dashboard.html is stale` | Data or `build.py` edited without regenerating outputs, or CRLF introduced on checkout | Run `python build.py`, verify `.gitattributes` is committed, run `git add --renormalize .`, commit, and push |
| `ALL GATES FAILED` in `build.py --check-only` | Broken row, invalid score, multi-label code, layer mismatch, or cost-model drift in `data/` | Run `python build.py --check-only` locally to inspect the exact assertion error and fix the source CSV/JSON |
| `pages` job fails with permission error | Pages source not set to GitHub Actions after enabling `ENABLE_PAGES_DEPLOY` | Set **Settings -> Pages -> Source** to **GitHub Actions** |

---

## 6. Phase 5: Publishing to GitHub Pages (Only After Competition Approval)

Do **not** execute this phase until Billions Mini Case Competition 2026 rules allow public release.

### Pre-Publish Checklist
- [ ] Optional: Complete 2-person human IRR sign-off in `data/irr_human_review_sheet.csv`, update `scripts/compute_irr.py`, and re-run `python build.py`.
- [ ] Optional: Remove or generalize local Windows paths in `BUILD_LOG.md`, `docs/SOURCES.md` (line 3), and `scripts/export_coding.py` (lines 1 and 15).
- [ ] Confirm `README.md` confidentiality banner is updated once the repository goes public.

### Activation Steps
1. Change repository visibility from **Private** to **Public** (Settings -> General -> Danger Zone -> Change visibility), or confirm private Pages availability on your GitHub plan.
2. Open **Settings -> Pages -> Build and deployment** and set **Source** to **GitHub Actions**.
3. Open **Settings -> Secrets and variables -> Actions -> Variables** and click **New repository variable**:
   - Name: `ENABLE_PAGES_DEPLOY`
   - Value: `true`
4. Open **Actions -> CI -> Run workflow** (or push a small commit to `main`).
5. Confirm `Deploy dashboard to GitHub Pages` completes green. The workflow copies only `_site/` containing:
   - `index.html` (redirects to the HTML dashboard and links the PDF)
   - `.nojekyll`
   - `dashboard/livin_dormancy_dashboard.html`
   - `dashboard/livin_dormancy_dashboard.pdf`
6. Open the live URL `https://<OWNER-OR-ORG>.github.io/livin-dormancy-dashboard/` and verify:
   - Root URL redirects to `dashboard/livin_dormancy_dashboard.html`.
   - Browser DevTools **Network** tab shows **zero external requests** (zero CDNs, zero external fonts) and **zero 404s**.
   - Browser DevTools **Console** tab shows **zero errors**.
   - Right/left arrows, exhibit tabs, item pinning, `Sources` tab, Bear/Base/Bull toggle, and `Full report` toggle all work.
   - `https://<OWNER-OR-ORG>.github.io/livin-dormancy-dashboard/dashboard/livin_dormancy_dashboard.pdf` opens all 4 landscape pages cleanly.

---

## 7. Rollback and Emergency Unpublish

- **Disable GitHub Pages immediately:** Set `ENABLE_PAGES_DEPLOY` to `false` in Actions Variables, then open **Settings -> Pages -> Unpublish site**.
- **Revert a faulty commit on `main` without rewriting history:**

```powershell
git revert <bad-commit-hash>
git push origin main
```

---

## 8. Dev Team Sign-Off Checklist

- [ ] Local gates pass (`python build.py --check-only`, drift check = 0 bytes, `pytest` = 19/19 passed)
- [ ] Private GitHub repository created with no pre-initialized template files
- [ ] `origin` remote added and `main` pushed cleanly
- [ ] `CI` workflow green on both `ubuntu-latest / Python 3.12` and `windows-latest / Python 3.12`
- [ ] `Deploy dashboard to GitHub Pages` confirmed **SKIPPED** while repo is private
- [ ] Branch protection enabled on `main` requiring both CI matrix checks
- [ ] Release tag `v1.2.0` pushed
- [ ] *(Post-competition only)* `ENABLE_PAGES_DEPLOY=true` enabled and live Pages URL verified with zero external CDN calls
