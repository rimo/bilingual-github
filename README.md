# Bilingual-GitHub 

## Overview
The bilingual-github repository provides reusable GitHub Actions workflows for translating GitHub issues and comments.
This documentation explains how to use the workflows for:
- Translating GitHub Issues
- Translating GitHub Comments

## Translation Behavior
- Translation only occurs when an issue has the "**need translation**" label
- When the label is present:
  - The issue content will be translated
  - All comments on that issue will be translated
  - Any edits to the issue or its comments will trigger new translations
- If an issue doesn't have the **"need translation"** label:
  - No translation will occur for the issue or its comments
  - The translation workflows will skip processing

## Steps to Use the Reusable Workflows in a Target Repository

#### 1. Translate GitHub Issues
To use the workflow for translating issues, create the following file in the target repository:
```bash
.github/workflows/translate-issues.yml
```
#### Code for the Calling Workflow (Translate Issues)
```python
name: Translate GitHub Issues

on:
  issues:
    types:
      - labeled
      - edited

jobs:
  call-translate-issues:
    if: |
      github.event.label.name == 'need translation' ||
      (github.event.action == 'edited' && contains(github.event.issue.labels.*.name, 'need translation'))
    uses: rimo/bilingual-github/.github/workflows/translate-issues.yml@main
    secrets:
      OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
    with:
      issue_number: ${{ github.event.issue.number }}
```
#### 2. Translate GitHub Comments
To use the workflow for translating comments, create the following file in the target repository:
```base
.github/workflows/translate-comments.yml
```
#### Code for the Calling Workflow (Translate Comments)
```python
name: Translate Issue Comments

on:
  issue_comment:
    types:
      - created
      - edited
  issues:
    types:
      - labeled

jobs:
  call-translate-comments:
    if: |
      (github.event_name == 'issues' && github.event.label.name == 'need translation') ||
      github.event_name == 'issue_comment'
    uses: rimo/bilingual-github/.github/workflows/translate-comments.yml@main
    secrets:
      OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
    with:
      issue_number: ${{ github.event.issue.number }}
      comment_id: ${{ github.event.comment.id || '' }}
```
#### 3. Translate .md files
The recommended setup calls the reusable workflow with `output_mode: artifact` and passes **no secrets**.
The reusable workflow reads the OpenAI API key and the translation GitHub App's ID and private key from
Secret Manager (`rimo-prod`) with Workload Identity Federation. The pool (`github-translation`, managed in
rimo/iac-google-cloud `terraform/platform/wif/prod`) exchanges tokens only for runs on `refs/heads/main` of a
listed repository that call this repository's `translate.yml` / `translate-markdown.yml`, so a workflow
rewritten on a PR branch cannot read the keys.

- Trigger on `pull_request_target`: the run uses the workflow file from main. Do not check out or run the PR's
  code in the caller (the example reads the changed files from the API). Skip PRs from forks.
- Grant `contents: read` and `id-token: write` to the calling job.
- The `translate-markdown` job translates and uploads the result as the `translations` artifact; it never holds a
  push credential. The `push-translations` job mints a token of the translation App limited to the calling
  repository (`permission-contents: write`), applies only `.md` files from the artifact and pushes them to the PR
  branch as `rimo-translation-bot[bot]` (the translator uses that name to tell its own commits from human edits).
- Pushes made with the App token trigger the PR's CI on the translation commit.
- To use it from a new repository, add the repository to `translation_repositories` in rimo/iac-google-cloud
  `terraform/platform/wif/prod/locals.tf`.

The `translations` artifact contains:
- `files/<repo-relative path>`: added or modified files.
- `deleted-files`: NUL-separated list of repo-relative paths to delete (e.g. translations of deleted sources,
  or `foo.md` renamed to `foo.en.md`).

```base
.github/workflows/translate-markdown.yml
```
```yaml
name: Translation Markdown

# pull_request_target: the run uses this file from main, so rimo/bilingual-github can read the translation keys from
# Secret Manager (the pool's condition admits refs/heads/main only). No job here checks out or runs the PR's code.
on:
  pull_request_target:
    types: [opened, synchronize, reopened, labeled, unlabeled]
    paths:
      - "**.md"

# Prevent concurrent runs for the same PR
concurrency:
  group: translation-${{ github.event.pull_request.number }}
  cancel-in-progress: true

permissions:
  contents: read

jobs:
  debug-info:
    runs-on: blacksmith-2vcpu-ubuntu-2404
    steps:
      - name: Debug Information
        env:
          EVENT_NAME: ${{ github.event_name }}
          REF: ${{ github.ref }}
          PR_NUMBER: ${{ github.event.number }}
          BASE_BRANCH: ${{ github.base_ref }}
          HEAD_BRANCH: ${{ github.head_ref }}
          COMMIT_HASH: ${{ github.sha }}
        run: |
          echo "Event Name: $EVENT_NAME"
          echo "Ref: $REF"
          echo "PR Number: $PR_NUMBER"
          echo "Base Branch: $BASE_BRANCH"
          echo "Head Branch: $HEAD_BRANCH"
          echo "Commit Hash: $COMMIT_HASH"

  check-markdown-changes:
    needs: debug-info
    # Translations are pushed to the PR branch, which must be in this repository.
    if: github.event.pull_request.head.repo.full_name == github.repository
    runs-on: blacksmith-2vcpu-ubuntu-2404
    permissions:
      pull-requests: read
    outputs:
      has_changes: ${{ steps.check.outputs.has_changes }}
      is_initial_setup: ${{ steps.check.outputs.is_initial_setup }}
      changed_files: ${{ steps.check.outputs.changed_files }}
      deleted_files: ${{ steps.check.outputs.deleted_files }}
      skip_translation: ${{ steps.check.outputs.skip_translation }}
      is_pr: ${{ steps.check.outputs.is_pr }}
      pr_number: ${{ steps.check.outputs.pr_number }}
      target_branch: ${{ steps.check.outputs.target_branch }}
    steps:
      - name: Check for changes
        id: check
        env:
          GH_TOKEN: ${{ github.token }}
          EVENT_NAME: ${{ github.event_name }}
          PR_LABELS: ${{ toJson(github.event.pull_request.labels) }}
          COMMIT_MESSAGE: ${{ github.event.head_commit.message }}
          PR_TITLE: ${{ github.event.pull_request.title }}
          PR_NUMBER: ${{ github.event.number }}
          HEAD_REF: ${{ github.head_ref }}
        run: |
          # Check if this is a PR event and if it has the translation label
          if [[ "$EVENT_NAME" == "pull_request_target" ]]; then
            HAS_LABEL=$(echo "$PR_LABELS" | jq -r '.[] | select(.name == "need markdown translation") | .name')

            if [[ "$HAS_LABEL" != "need markdown translation" ]]; then
              echo "should_translate=false" >> $GITHUB_OUTPUT
              echo "skip_reason=missing_label" >> $GITHUB_OUTPUT
              echo "skip_translation=true" >> $GITHUB_OUTPUT
              echo "has_changes=false" >> $GITHUB_OUTPUT
              echo "Translation label 'need markdown translation' not found on PR"
              exit 0
            fi
          fi

          # Check if commit message contains [skip-translation] or is a merge commit
          COMMIT_MSG="${COMMIT_MESSAGE:-$PR_TITLE}"
          if [[ "$COMMIT_MSG" == *"[skip-translation]"* ]] || [[ "$COMMIT_MSG" == "Merge pull request"* ]] || [[ "$COMMIT_MSG" == "Merge branch"* ]]; then
            echo "skip_translation=true" >> $GITHUB_OUTPUT
            echo "has_changes=false" >> $GITHUB_OUTPUT
            echo "Skipping translation due to [skip-translation] flag or merge commit"
            exit 0
          fi

          echo "skip_translation=false" >> $GITHUB_OUTPUT

          # This is always a PR event now
          echo "is_pr=true" >> $GITHUB_OUTPUT
          echo "pr_number=$PR_NUMBER" >> $GITHUB_OUTPUT
          echo "target_branch=$HEAD_REF" >> $GITHUB_OUTPUT

          # Files changed by the PR (the same set as `git diff base...head`), read from the API so that the PR is not checked out
          PR_FILES=$(gh api --paginate "repos/${GITHUB_REPOSITORY}/pulls/${PR_NUMBER}/files" --jq '.[] | [.status, .filename] | @tsv')

          CHANGED_FILES=$(echo "$PR_FILES" | awk -F '\t' '$1 != "removed" { print $2 }' | grep -E '\.md$|\.en\.md$|\.ja\.md$' || true)

          # Remove duplicates and format
          CHANGED_FILES=$(echo "$CHANGED_FILES" | tr ',' '\n' | sort -u | tr '\n' ',' | sed 's/,$//')

          echo "Changed markdown files: $CHANGED_FILES"

          # Check for deleted markdown files in the PR
          DELETED_FILES=$(echo "$PR_FILES" | awk -F '\t' '$1 == "removed" { print $2 }' | grep -E '\.md$|\.en\.md$|\.ja\.md$' || true)
          DELETED_FILES=$(echo "$DELETED_FILES" | tr '\n' ',' | sed 's/,$//')

          echo "Deleted files: $DELETED_FILES"

          if [[ -n "$CHANGED_FILES" ]] || [[ -n "$DELETED_FILES" ]]; then
            echo "has_changes=true" >> $GITHUB_OUTPUT
          else
            echo "has_changes=false" >> $GITHUB_OUTPUT
          fi

          echo "changed_files=$CHANGED_FILES" >> $GITHUB_OUTPUT
          echo "deleted_files=$DELETED_FILES" >> $GITHUB_OUTPUT
          echo "is_initial_setup=false" >> $GITHUB_OUTPUT

  trigger-markdown-translation:
    needs: check-markdown-changes
    if: needs.check-markdown-changes.outputs.has_changes == 'true' && needs.check-markdown-changes.outputs.skip_translation == 'false'
    uses: rimo/bilingual-github/.github/workflows/translate-markdown.yml@main
    permissions:
      contents: read
      id-token: write
    with:
      output_mode: artifact
      is_initial_setup: ${{ needs.check-markdown-changes.outputs.is_initial_setup == 'true' }}
      changed_files: ${{ needs.check-markdown-changes.outputs.changed_files }}
      deleted_files: ${{ needs.check-markdown-changes.outputs.deleted_files }}
      is_pr: ${{ needs.check-markdown-changes.outputs.is_pr == 'true' }}
      pr_number: ${{ needs.check-markdown-changes.outputs.pr_number }}
      target_branch: ${{ needs.check-markdown-changes.outputs.target_branch }}
```

> `output_mode: commit` (the default) and the `OPENAI_API_KEY` / `RIMO_GITHUB_APP_ID` / `RIMO_GITHUB_APP_PRIVATE_KEY`
> secrets of the reusable workflow are deprecated and will be removed after all callers migrate to `output_mode: artifact`.
> Callers still using `commit` must grant `contents: write` to the calling job.
> `translate.yml` reads the OpenAI API key from Secret Manager in the same way when `OPENAI_API_KEY` is not passed
> (trigger on `issues` / `issue_comment` / `pull_request_target` and grant `id-token: write`).

## Steps to Configure the Target Repository

#### 1. Add Secrets
- Navigate to target repository's settings on GitHub.
- Under **Security > Secrets and variables > Actions**, add the following
  secret:
  - **OPENAI_API_KEY:** Your OpenAI API key for translations.
  - Not needed when the repository is listed in `translation_repositories` (see above): the keys are read from
    Secret Manager. Do not add the GitHub App's private key as a GitHub secret.

#### 2. Enable the Workflows
Ensure that GitHub Actions are enabled for the repository. The workflows will trigger on the following events:
- **Translate Issues:**
  - When an issue is created or edited.
- **Translate Comments:**
  - When a comment is added or edited.

#### 3. Create the Required Label
- Go to your repository's **Issues > Labels**
- Create a new label named **"need translation"**
- This label will be used to control which issues get translated
  
## Testing the Integration

#### 1. Translate Issues
- Open or edit an issue in the target repository.
- Add the "need translation" label to the issue
- The ```call-translate-issues``` job will trigger and translate the issue.

#### 2. Translate Comments
- Add or edit a comment in an issue in the target repository.
- The ```call-translate-comments``` job will trigger and translate the comment.

#### 3. Monitor the Workflow
- Go to the **Actions** tab in the target repository.
- Check the status of the ```Translate GitHub Issues``` and ```Translate Issue Comments``` workflows.
- If successful, the translated content will appear in the issue or 
  comment.
