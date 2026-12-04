# Release and Tagging Procedure

This document is a maintainer checklist, not evidence that a release has been produced. A release tag identifies a source revision; a signature helps establish that the holder of a trusted signing key created the tag. Neither one certifies the quality or security of the contents.

## Revision and distribution policy

- Prefer a signed release tag when the consumer can verify its signing key through an independent trusted channel.
- Until a verified release tag is available, pin consumers to a full commit SHA that they have reviewed. A SHA identifies content but does not authenticate who published it.
- Do not use a mutable branch such as `main` as the default distribution reference. Branch-based examples must be labeled unpinned.
- Before running repository scripts or installing hooks described in [`CLAUDE.md`](CLAUDE.md), review their exact commands, effects, permissions, dependencies, skip conditions, and failure behavior.

## Preparing a release

1. **Confirm authority and scope.** Obtain maintainer approval for the release, tag name, release notes, and publication. Confirm the intended source repository and target commit.
2. **Review the source revision.** Inspect the complete diff since the previous release (or, for the first release, the intended baseline). Review scripts and hook configuration; do not treat instructions, CI scans, or a clean validator as a security certification.
3. **Check repository state.** Require a clean worktree, an expected branch, and a recorded full commit SHA. Do not include unreviewed or generated local files.
4. **Refresh generated metadata.** Run `python3 scripts/validate-skill.py --write-index`, then inspect the resulting `index.json` diff.
5. **Run the repository checks from the selected commit:**
   - `python3 scripts/validate-skill.py`
   - `python3 -m unittest discover -s scripts -p "test_*.py" -v`
   - `./scripts/ci-gate.sh`
   - `git diff --check`
6. **Prepare release notes.** Summarize user-visible changes, compatibility considerations, known limitations, and checks actually run. Keep all claims scoped to the evidence; do not imply model benchmark gains, external certification, or enforcement that is not present.
7. **Verify the release checklist below.** Resolve blockers or disclose them explicitly before proceeding.

## Creating and verifying a signed tag

A maintainer with a configured signing key can create and inspect the tag locally:

```bash
git tag -s v1.0.0 -m "DevSkill v1.0.0"
git tag -v v1.0.0
```

Before publication, verify that the reported signing key belongs to an authorized maintainer using a trusted channel independent of this repository. Record the tag name and full commit SHA in the release notes. If the tag cannot be verified, stop and resolve the signing issue; do not silently substitute an unsigned tag.

After owner approval, a maintainer may publish the tag and create the hosted release using the repository's authorized process. This document does not authorize an agent to push, create tags, or publish releases.

## v1.0.0 release checklist

- [ ] A maintainer approved the release and selected the exact source commit.
- [ ] The worktree is clean, and the full commit SHA is recorded.
- [ ] All intended source changes, internal links, and generated index entries are reviewed.
- [ ] The validator, script unit tests, repo-mode CI gate, and whitespace check completed with exit code 0; their actual output is retained.
- [ ] The scope and limitations of helper scripts and `CLAUDE.md` hooks are understood and described accurately.
- [ ] No unresolved case-insensitive path collision or broken internal link remains.
- [ ] Documentation describes guidance and reference designs honestly; it does not promise universal model behavior, benchmark improvement, or unimplemented enforcement.
- [ ] Release notes state known limitations and contain no unverified attribution, dates, source links, or performance claims.
- [ ] The release tag is signed, and its signing key was independently verified.
- [ ] `git tag -v v1.0.0` succeeds and reports the expected signer and source revision.
- [ ] The maintainer reviewed the final tag and release notes before publication.
- [ ] The hosted release is published only after explicit maintainer approval.

<!-- devskill:eof path=RELEASING.md read-check=717197 -->
