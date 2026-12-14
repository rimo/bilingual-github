# バイリンガル-GitHub

## 概要
bilingual-github リポジトリは、GitHubのIssueやコメントを翻訳するための再利用可能なGitHub Actionsワークフローを提供します。 このドキュメントでは、以下のワークフローの使用方法について説明します：
- GitHubのIssueの翻訳
- GitHubのコメントの翻訳

## 翻訳の動作
- Issue に **「need translation」** ラベルが付いている場合のみ翻訳が実行されます。
- ラベルが付いている場合：
  - Issue の内容が翻訳される
  - その Issue 内のすべてのコメントが翻訳される
  - Issue やコメントが編集されると、新しい翻訳が実行される
- **「need translation」** ラベルがない場合:
  - Issue やコメントは翻訳されない
  - 翻訳ワークフローは処理をスキップする

## 対象リポジトリで再利用可能なワークフローを使用する手順

#### 1. GitHubのIssueを翻訳

Issueを翻訳するためのワークフローを使用するには、対象リポジトリに以下のファイルを作成してください：
```bash
.github/workflows/translate_issues.yml
```
#### 呼び出しワークフローのコード (Issueの翻訳)
```python
name: Translate GitHub Issues

on:
  issues:
    types:
      - opened
      - edited

jobs:
  call-translate-issues:
    uses: rimo/bilingual-github/.github/workflows/translate-issues.yml@main
    secrets:
      OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
    with:
      issue_number: ${{ github.event.issue.number }}
```
#### 2. GitHubのコメントを翻訳
コメントを翻訳するためのワークフローを使用するには、対象リポジトリに以下のファイルを作成してください：
```base
.github/workflows/translate_comments.yml
```
#### 呼び出しワークフローのコード (コメントの翻訳)
```python
name: Translate Issue Comments

on:
  issue_comment:
    types:
      - created
      - edited

jobs:
  call-translate-comments:
    uses: rimo/bilingual-github/.github/workflows/translate-comments.yml@main
    secrets:
      OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
    with:
      issue_number: ${{ github.event.issue.number }}
      comment_id: ${{ github.event.comment.id }}
```
    
#### 3. .mdファイルを翻訳
推奨構成では、再利用ワークフローを `output_mode: artifact` で呼び出し、シークレットは**何も渡しません**。
再利用ワークフローは、OpenAI の API キーと翻訳用 GitHub App の ID・秘密鍵を、Workload Identity 連携で
Secret Manager(`rimo-prod`)から読みます。pool(`github-translation`。rimo/iac-google-cloud の
`terraform/platform/wif/prod` で管理)がトークンを交換するのは、登録したリポジトリの `refs/heads/main` で動き、
このリポジトリの `translate.yml` / `translate-markdown.yml` を呼んだ run だけです。PR のブランチで書き換えた
ワークフローからは鍵を読めません。

- `pull_request_target` で起動します(run は main のワークフロー定義で動きます)。呼び出し側で PR のコードを
  checkout・実行しないでください(例では変更ファイルを API で取得します)。fork からの PR は対象外にします。
- 呼び出し側ジョブには `contents: read` と `id-token: write` を付けます。
- `translate-markdown` ジョブは翻訳して結果を `translations` artifact としてアップロードするだけで、push 用の認証情報を
  持ちません。`push-translations` ジョブが、呼び出し元のリポジトリだけに限定した翻訳用 App のトークン
  (`permission-contents: write`)を発行し、artifact の `.md` ファイルだけを適用して、`rimo-translation-bot[bot]` として
  PR のブランチに push します(翻訳処理はこの名前でボットの翻訳と人の編集を区別します)。
- App のトークンで push したコミットでは PR の CI が実行されます。
- 新しいリポジトリから使うときは、rimo/iac-google-cloud の `terraform/platform/wif/prod/locals.tf` の
  `translation_repositories` にリポジトリを足してください。

`translations` artifact の中身:
- `files/<リポジトリ相対パス>`: 追加・変更されたファイル
- `deleted-files`: 削除すべきリポジトリ相対パスの NUL 区切りリスト (削除された原文に対応する翻訳や、`foo.md` → `foo.en.md` のリネーム元など)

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

> 再利用ワークフローの `output_mode: commit` (既定値) と `OPENAI_API_KEY` / `RIMO_GITHUB_APP_ID` / `RIMO_GITHUB_APP_PRIVATE_KEY`
> シークレットは非推奨です。すべての呼び出し元が `output_mode: artifact` に移行した後に削除します。`commit` を使い続ける場合は、
> 呼び出し側ジョブに `contents: write` が必要です。
> `translate.yml` も、`OPENAI_API_KEY` を渡さなければ同じ方法で Secret Manager から OpenAI の API キーを読みます
> (`issues` / `issue_comment` / `pull_request_target` で起動し、`id-token: write` を付けてください)。

## 対象リポジトリを設定する手順

#### 1. シークレットを追加
- GitHubで対象リポジトリの設定ページに移動します。
- **セキュリティ > シークレットと変数 > Actions**の下に、以下のシークレットを追加します：
  - **OPENAI_API_KEY:** 翻訳用のOpenAI APIキー。
  - `translation_repositories`(上記)に登録したリポジトリでは不要です(鍵は Secret Manager から読みます)。GitHub App の秘密鍵を GitHub のシークレットに追加しないでください。

#### 2. ワークフローを有効化
対象リポジトリでGitHub Actionsが有効化されていることを確認してください。以下のイベントでワークフローがトリガーされます：
- **Issueの翻訳:**
  - Issueが作成または編集されたとき。
- **コメントの翻訳:**
  - コメントが追加または編集されたとき。

## 統合のテスト

#### 1. Issueの翻訳
- 対象リポジトリでIssueを作成または編集します。
- 「need translation」 というラベルを作成します。
- ```call-translate-issues``` ジョブがトリガーされ、Issueが翻訳されます。

#### 2. コメントの翻訳
- 対象リポジトリのIssueでコメントを追加または編集します。
- ```call-translate-comments``` ジョブがトリガーされ、コメントが翻訳されます。

#### 3. ワークフローの監視
- 対象リポジトリの**Actions**タブに移動します。
- ```Translate GitHub Issues```と```Translate Issue Comments```ワークフローのステータスを確認します。
- 成功した場合、翻訳された内容がIssueまたはコメントに表示されます。
