# Document Consistency Checker

Push `.docx` files to this repo (via the GitHub web upload, `git push`, or the
GitHub desktop app) and a GitHub Action automatically checks that every
cross-reference between documents is still accurate — e.g. Document 2 says
"as required by Document 1", but Document 1 was since renamed/renumbered to
"Document 1.1". If any reference is stale or points to a document that
doesn't exist, the check fails with a clear error message pointing at the
exact file and sentence.

## How it works

1. Put your `.docx` files in the `documents/` folder (flat, or in
   subfolders — it scans recursively).
2. Each file's *own* identity is read from its **filename** — e.g.
   `Document 1.1.docx` is understood as "Document 1, version 1.1".
3. The text *inside* every document is scanned for references like
   "Document 1", "Doc 2", "Document 3.2", etc.
4. Each reference is checked against the current registry of documents:
   - Reference points to a document number that doesn't exist → **error**
   - Reference's version doesn't match the file's current version → **error**
   - Two files claim to be the same document number → **error**
   - A file's name doesn't match the identity pattern at all → **warning**
     (it's still scanned for references, it just can't be referenced itself)
5. On every push, GitHub Actions runs this check automatically. If there are
   any errors, the check fails (red X) and you'll see the exact problem
   under the "Actions" tab, plus inline annotations on the commit/PR.

This repo already contains two sample files in `documents/` that reproduce
your exact scenario — `Document 1.1.docx` (renamed) and `Document 2.docx`
(still says "Document 1"). Push as-is and you'll see the check fail; fix the
reference in Document 2 and push again to see it pass. Delete the samples
once you're ready to add your real files.

## Getting this onto GitHub

1. Create a new, empty repository on github.com (don't initialize it with a
   README — this folder already has one).
2. From inside this folder:
   ```bash
   git add -A
   git commit -m "Initial commit: document consistency checker"
   git branch -M main
   git remote add origin https://github.com/<your-org>/<your-repo>.git
   git push -u origin main
   ```
3. Go to the "Actions" tab of your repo on GitHub — you should see the
   check running (and failing on the sample files, as expected).

## Uploading files without using git

Anyone on your team can add/replace documents straight from the browser:
`Add file` → `Upload files` on the GitHub repo page, drop the `.docx`
files into the `documents/` folder, and commit. The Action runs
automatically on that commit — no local git setup needed. This is what
scales to people uploading 100–500 files at a time: GitHub's web uploader
accepts multi-file drag-and-drop, and the check runs once, over everything,
after the commit lands.

## Tuning it to your naming conventions

Open `config.yaml`. The two regex patterns control how identities and
references are recognized:

- `identity_pattern` — how to read a file's own number+version from its
  **filename**.
- `reference_pattern` — how to spot a reference to another document inside
  a document's **text**.

The defaults handle "Document 1", "Doc 2", "Document 1.1", "Doc-3 v2", etc.
(case-insensitive). If your real documents use a different convention (e.g.
`SOP-014` or `Policy #7`), update the patterns to match — each needs two
capture groups: `(number)` and an optional `(version)`.

`strict_bare_references: true` means a bare mention like "Document 1" (no
version) is flagged as stale the moment Document 1 has moved past its base
version. Set it to `false` if you want bare references to always be
considered fine regardless of version.

## Running it locally

```bash
pip install -r requirements.txt
python scripts/check_consistency.py
```

Add `--gha` to get GitHub Actions-style `::error::` annotations instead of
plain text, and `--report path.md` to change where the markdown report is
written (default: `consistency_report.md`, also uploaded as a build artifact
by the workflow).

## Limitations / next steps

- Identity comes from the **filename**, not document metadata — keep your
  filenames as the source of truth for numbering/versioning.
- It matches on document *number*, not arbitrary titles — if you need
  matching by full title instead, adjust the regex patterns.
- It doesn't (yet) diff document *content*, only the number/version
  references between documents. Say if you'd also like content-level diffing
  (e.g. flagging when a referenced clause number no longer exists) and this
  can be extended.
