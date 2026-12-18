# Working on Blunderprint

Setup, checks and code conventions are in [CONTRIBUTING.md](CONTRIBUTING.md). This file is the flow every change
follows, in this order. Don't skip a step, and stop where a step says to wait for the human.

## The flow

1. **Design first.** Before any code, make a design canvas for the change (a claude.ai artifact, one canvas per
   feature) with the Blunderprint design system: the screens before and after, the exact UI text, and the
   states (empty, error, after an answer). List what changes and what stays.
2. **Handoff for human review.** Share the canvas link with what's in it and the open questions. **Stop and wait**
   for sign-off. No code until the design is approved; rework the canvas for each round of feedback.
3. **Branch.** Create the branch from an up-to-date `origin/main`, named for the change: `fix/<name>` for fixes
   (e.g. `fix/puzzle-drill-screen`), `feat/<name>` for features.
4. **Code.** Implement the approved design, with tests (see CONTRIBUTING.md). Add a CHANGELOG line under
   `Unreleased` for anything a user would notice. Run the CI checks locally before going on:
   `ruff check src tests tools`, `basedpyright`, `python -m pytest -m "not network"`.
5. **Build locally.** The Desktop shortcut runs the portable copy in `dist\Blunderprint`, not the source.
   Check the app isn't running (ask before closing it), run `.venv\Scripts\python.exe tools\make_portable.py`,
   check the built copy has the change on a throwaway `BLUNDERPRINT_DATA` folder (never the real data), then
   start it from the Desktop shortcut.
6. **Let the human test.** Say what changed and where to look in the app. **Stop and wait** until they've tried
   it and said it's good; fix what they find and rebuild.
7. **Commit with GitHub Desktop, using Chrome.** git isn't on PATH: use GitHub Desktop's bundled git
   (`%LOCALAPPDATA%\GitHubDesktop\app-<version>\resources\app\git\cmd\git.exe`; look the version folder up).
   Commit, push the branch, then open the pull request on github.com in Chrome (Claude in Chrome).
8. **Merge when CI/CD is green.** Watch the PR's checks in Chrome. When all are green, merge with a merge commit
   ("Merge pull request #N"). If a check fails, fix it on the branch and push again.
9. **Delete the old branch.** Delete it on GitHub and locally, switch back to `main` and pull, so the next
   change starts clean.
