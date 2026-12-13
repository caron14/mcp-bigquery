# クイックスタート（日本語）

## 資格情報なしで試す

[uv](https://docs.astral.sh/uv/getting-started/installation/) をインストールし、
Claude Code を使うプロジェクトのディレクトリで次を実行します。
別のホストを使う場合は、`claude-code` を[使用するホスト名](../hosts.md)に置き換えてください。

```bash
uvx mcp-bigquery init                             # 対話ウィザードで設定
uvx mcp-bigquery init --host claude-code --demo   # Claude Code 向けワンライナー
```

`.mcp.json` に `mcp-bigquery` の設定を追加します。同名の設定があれば上書きします。
事前に内容を確認するには `--dry-run` を付けてください。

ホストを再起動し、「mcp-bigquery で analytics のテーブル一覧を見せて」と質問します。
`users`、`events`、`orders` の3件が表示されれば接続成功です。
デモのSQL検証結果と料金はサンプルです。実環境に切り替えるには、次の手順で
`--demo` を外して再設定してください。

`uvx mcp-bigquery --demo` を直接実行すると、端末でMCPクライアントの接続を待ちます。
質問はホスト側で入力します。

## 実環境で使う（5分）

1. [uv](https://docs.astral.sh/uv/getting-started/installation/) をインストール
2. Google 認証：

```bash
gcloud auth application-default login
```

3. 診断と自動設定：

```bash
uvx mcp-bigquery doctor --project あなたのプロジェクトID
uvx mcp-bigquery init --host claude-code --project あなたのプロジェクトID
```

設定ファイルを確認するには `uvx mcp-bigquery doctor --host claude-code` を実行します。

4. MCP ホストを再起動して質問する：

- 「私の BigQuery プロジェクトにあるデータセットを教えて」
- `/bq-check-cost` プロンプトに SQL を貼る（検証＋コスト見積もり、実行はされません）
- `/bq-explain-table analytics.users`（テーブル説明）

手動設定の例（VS Code はキーが `"servers"` です。ホスト別ガイド参照）：

```json
{
  "mcpServers": {
    "mcp-bigquery": {
      "command": "uvx",
      "args": ["mcp-bigquery"],
      "env": { "BQ_PROJECT": "あなたのgcpプロジェクトID" }
    }
  }
}
```

詳細： [ホスト別セットアップ](../hosts.md) ·
[認証と IAM](../authentication.md) ·
[トラブルシューティング](../troubleshooting.md) ·
[プロンプト集](../prompts.md)
