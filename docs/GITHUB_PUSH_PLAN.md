# GitHub Push and Deployment Implementation Plan

> [!IMPORTANT]
> **Competition confidentiality guardrail:** Create the GitHub repository as **PRIVATE** first and keep it private until Billions Mini Case Competition 2026 rules allow public publishing. The GitHub Pages deployment job in [ci.yml](file:///C:/Users/picol/livin-dormancy-dashboard/.github/workflows/ci.yml) is already gated behind `vars.ENABLE_PAGES_DEPLOY == 'true'`, so pushing to a private repo will not publish a live site.

**Local repository path:** `C:\Users\picol\livin-dormancy-dashboard`  
**Branch:** `main` (11 clean local commits, zero remote configured, working tree clean)  
**Current release:** `v1.2.0`  
**Repo copy of this plan:** [GITHUB_PUSH_PLAN.md](file:///C:/Users/picol/livin-dormancy-dashboard/docs/GITHUB_PUSH_PLAN.md)

---

## 1. Change Logs Already Saved in the Folder

Every build step, verification run, and release change is logged inside `C:\Users\picol\livin-dormancy-dashboard`:

| File | What It Contains |
|---|---|
| [BUILD_LOG.md](file:///C:/Users/picol/livin-dormancy-dashboard/BUILD_LOG.md) | Chronological log of all 14 build steps, test outcomes, and the exact 11-commit push sequence |
| [CHANGELOG.md](file:///C:/Users/picol/livin-dormancy-dashboard/CHANGELOG.md) | SemVer release notes for `v1.0.0`, `v1.1.0`, and `v1.2.0` |
| [docs/SOURCES.md](file:///C:/Users/picol/livin-dormancy-dashboard/docs/SOURCES.md) | Source provenance register for every metric (`Official`, `External`, `Derived`, `Team Estimate`) |
| [docs/CODING_RUBRIC.md](file:///C:/Users/picol/livin-dormancy-dashboard/docs/CODING_RUBRIC.md) | Mutually exclusive `C1`-`C12` coding rules for all 623 Google Play reviews |
| [docs/GITHUB_PUSH_PLAN.md](file:///C:/Users/picol/livin-dormancy-dashboard/docs/GITHUB_PUSH_PLAN.md) | Copy of this dev-team handoff plan committed inside the repo |
| [.github/workflows/ci.yml](file:///C:/Users/picol/livin-dormancy-dashboard/.github/workflows/ci.yml) | Cross-OS CI matrix (`ubuntu-latest` + `windows-latest`) and gated GitHub Pages deploy |
| [.gitattributes](file:///C:/Users/picol/livin-dormancy-dashboard/.gitattributes) | Enforces LF line endings on generated HTML and JSON so cross-OS drift checks match |

---

## 2. Phase 1: Pre-Push Verification (Local)

Run these commands from `C:\Users\picol\livin-dormancy-dashboard` before attaching a remote.

### Verify git state and history

```powershell
Set-Location 'C:\Users\picol\livin-dormancy-dashboard'
git status --short
git branch -a
git remote -v
git log --reverse --oneline
```

Expected output:
- `git status --short` is empty.
- Active branch is `* main`.
- `git remote -v` is empty.
- All 11 local commits appear in order from `c632d2a`.

### Run gates, exact CI drift check, and test suite

```powershell
python build.py --check-only
$env:RUNNER_TEMP = [System.IO.Path]::GetTempPath()
python -c "import os, pathlib, subprocess, sys; tmp = pathlib.Path(os.environ['RUNNER_TEMP']); subprocess.run([sys.executable, 'build.py', '--out-html', str(tmp / 'dashboard.html'), '--out-summary', str(tmp / 'summary.json')], check=True); pairs = [('data/summary_metrics.json', tmp / 'summary.json'), ('dashboard/livin_dormancy_dashboard.html', tmp / 'dashboard.html')]; [sys.exit(f'{a} is stale; re-run: python build.py') for a, b in pairs if pathlib.Path(a).read_bytes() != b.read_bytes()]; print('Drift check passed (0 bytes diff)')"
python -m pytest tests -v
```

Expected output:
- `ALL GATES PASSED: 623 rows (309 neg) | Layers: Gate 55.0% / Wall 28.2% / Void 16.8% | Cost model: Rp1.86T (3.4% FY24 profit)`
- `Drift check passed (0 bytes diff)`
- `19 passed` locally (`11` unit/gate tests + `8` Playwright browser tests).

### Privacy, secrets, and asset check

- **Zero secrets or raw binaries:** No API keys, credentials, external CDNs, or raw competition binaries are committed.
- **No Git LFS required:** Largest files are [livin_dormancy_dashboard.pdf](file:///C:/Users/picol/livin-dormancy-dashboard/dashboard/livin_dormancy_dashboard.pdf) (~244 KB) and [livin_dormancy_dashboard.html](file:///C:/Users/picol/livin-dormancy-dashboard/dashboard/livin_dormancy_dashboard.html) (~169 KB).
- **Path hygiene note:** Runtime files (`build.py`, `index.html`, `dashboard/livin_dormancy_dashboard.html`, `data/`, `.github/workflows/ci.yml`) contain zero local usernames or drive paths. Three provenance/helper files (`BUILD_LOG.md`, `docs/SOURCES.md` line 3, and `scripts/export_coding.py` lines 1 and 15) record local Windows source paths. They are safe for a private repo; review or generalize them before ever switching to public.
- **Author identity:** Local commits use `Forlorn0X <369049787+Forlorn0X@users.noreply.github.com>`. If org policy requires a different identity for future commits, update `git config user.name` and `git config user.email` before committing new work.

---

## 3. Phase 2: Create the Private GitHub Repository

### Option A: GitHub Web UI
1. Click **New repository** under the target account or organization.
2. Name the repository `livin-dormancy-dashboard`.
3. Select **Private**.
4. Leave **Add a README file**, **Add .gitignore**, and **Choose a license** all **unchecked**.
5. Click **Create repository**.

### Option B: GitHub CLI

```powershell
gh repo create <OWNER-OR-ORG>/livin-dormancy-dashboard --private --description "Auditable zero-CDN interactive dormancy diagnosis dashboard for Livin' by Mandiri (Billions Mini Case 2026)"
```

### Repository Protection Settings
1. Confirm default branch is `main`.
2. Verify `ENABLE_PAGES_DEPLOY` is **not set** in **Settings -> Secrets and variables -> Actions -> Variables**.
3. After the first CI run completes, add a branch protection rule for `main`:
   - Require pull requests before merging future changes.
   - Require passing status checks: `ubuntu-latest / Python 3.12` and `windows-latest / Python 3.12`.
   - Disable force pushes to `main`.

---

## 4. Phase 3: Push to GitHub

```mermaid
flowchart LR
  A["Local main (11 commits)"] --> B["git remote add origin"]
  B --> C["Push to Private Repo"]
  C --> D["CI Matrix: Ubuntu + Windows"]
  D --> E["Pages Job Skipped (Private)"]
  E --> F["Tag v1.2.0"]
```

### Option A: Push Full Ordered History to `main` (Recommended)

Local `main` already separates configuration, data, validation gates, dashboard build, interactive deck v1.1, full-viewport layout v1.2, and CI/handoff into 11 atomic commits.

```powershell
Set-Location 'C:\Users\picol\livin-dormancy-dashboard'
git remote add origin https://github.com/<OWNER-OR-ORG>/livin-dormancy-dashboard.git
git remote -v
git push -u origin main
```

### Option B: Staged Milestone Push (If Reviewing Incrementally)

Push commit ranges sequentially to verify each milestone on GitHub:

```powershell
git remote add origin https://github.com/<OWNER-OR-ORG>/livin-dormancy-dashboard.git

# Stage 1: Config, coding rubric, sources, and audited data (Commits 1-2)
git push origin b75e833:refs/heads/main

# Stage 2: Build gates, static dashboard, PDF, previews, CI, LF fix (Commits 3-6)
git push origin 3fff7a1:refs/heads/main

# Stage 3: Interactive Deck Mode v1.1.0 + Playwright suite + previews (Commits 7-8)
git push origin 9be0079:refs/heads/main

# Stage 4: Full-viewport split layout v1.2.0 + Windows CI fix + push plan (Commits 9-11)
git push -u origin main
```

### Tag Release `v1.2.0` (After CI Turns Green)

```powershell
git tag -a v1.2.0 -m "Release v1.2.0: full-viewport interactive dashboard, 19 passing tests, 4-page PDF"
git push origin v1.2.0
```

---

## 5. Phase 4: Verify GitHub Actions CI

Open the **Actions** tab after pushing `main`:

1. **`ubuntu-latest / Python 3.12`** must pass all four steps: install `requirements.txt`, run `python build.py --check-only`, verify 0-byte drift on `data/summary_metrics.json` and `dashboard/livin_dormancy_dashboard.html`, and run `python -m pytest tests -q` (11 unit/gate tests run and pass; 8 Playwright tests skip cleanly because Playwright is not installed in CI).
2. **`windows-latest / Python 3.12`** must pass the same four steps.
3. **`Deploy dashboard to GitHub Pages`** must show **Skipped** while `ENABLE_PAGES_DEPLOY` is unset.

### Quick Troubleshooting

| CI Failure | Cause | Fix |
|---|---|---|
| `dashboard/livin_dormancy_dashboard.html is stale` | Data or `build.py` changed without rebuilding, or CRLF checkout drift | Run `python build.py`, confirm `.gitattributes` is tracked, run `git add --renormalize .`, commit, and push |
| `ALL GATES FAILED` | Invalid row count, rating, cause/layer mismatch, or cost drift in `data/` | Run `python build.py --check-only` locally and fix the reported assertion |
| `Deploy dashboard to GitHub Pages` permission error | Pages source not set to GitHub Actions after enabling deploy | Set **Settings -> Pages -> Source** to **GitHub Actions** |

---

## 6. Phase 5: Future Public GitHub Pages Launch (Post-Competition Only)

Execute this phase only after Billions Mini Case Competition 2026 rules permit public release.

1. *(Optional)* Complete 2-person human IRR in [irr_human_review_sheet.csv](file:///C:/Users/picol/livin-dormancy-dashboard/data/irr_human_review_sheet.csv), update `scripts/compute_irr.py`, and rebuild with `python build.py`.
2. *(Optional)* Generalize local Windows paths in `BUILD_LOG.md`, `docs/SOURCES.md` (line 3), and `scripts/export_coding.py` (lines 1 and 15).
3. Switch repository visibility from **Private** to **Public** (or enable private Pages on GitHub Team/Enterprise).
4. In **Settings -> Pages -> Build and deployment**, set **Source** to **GitHub Actions**.
5. In **Settings -> Secrets and variables -> Actions -> Variables**, add variable `ENABLE_PAGES_DEPLOY` = `true`.
6. Open **Actions -> CI -> Run workflow** on branch `main`.
7. Confirm the workflow deploys only `_site/` (`index.html`, `.nojekyll`, `dashboard/livin_dormancy_dashboard.html`, `dashboard/livin_dormancy_dashboard.pdf`).
8. Verify `https://<OWNER-OR-ORG>.github.io/livin-dormancy-dashboard/` loads with zero external network requests, zero console errors, working chart arrows/tabs/pinning/sources, and a working 4-page PDF at `/dashboard/livin_dormancy_dashboard.pdf`.

---

## 7. Rollback and Emergency Unpublish

- **Unpublish Pages immediately:** Set `ENABLE_PAGES_DEPLOY` to `false` in Actions Variables and click **Unpublish site** under **Settings -> Pages**.
- **Undo a bad commit safely without force-pushing:**

```powershell
git revert <bad-commit-hash>
git push origin main
```

---

## 8. Dev Team Sign-Off Checklist

- [ ] Local gates pass (`build.py --check-only`, 0-byte drift check, `pytest` = 19/19 passed)
- [ ] Private GitHub repository created with no pre-initialized template files
- [ ] `origin` remote added and `main` pushed cleanly
- [ ] Both CI jobs pass (`ubuntu-latest / Python 3.12` and `windows-latest / Python 3.12`)
- [ ] `Deploy dashboard to GitHub Pages` confirmed skipped while private
- [ ] Branch protection enabled on `main` requiring both CI jobs
- [ ] Release tag `v1.2.0` pushed
- [ ] *(Post-competition only)* `ENABLE_PAGES_DEPLOY=true` enabled and live Pages URL verified
