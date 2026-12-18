## C# の書き方

- `var` を使わず型を明示する。生成は原則 `型 変数 = new();`。宣言型と生成型が異なる場合などは具体型を明示する。
- 破棄するオブジェクトは原則 `using` 宣言を使う。適切な破棄のタイミングのために必要ならスコープを設ける。名前空間の `using` ディレクティブは通常どおり使う。
- 配列やリストの初期化にはコレクション式 `[]`、`[要素, ...]` を使う。省略可能な `private` は書かない。
- nullable を有効にし、値がない可能性を `?` と null 判定で扱う。警告を消すためだけに `!` を乱用しない。
- 値の分岐は読みやすい範囲で switch 式にする。単純な関数やプロパティは `=>` で書く。型の判定と取り出しは `is` などのパターンマッチングを使う。

```csharp
List<string> names = ["Alice", "Bob"];
List<string> results = new();
using FileStream stream = File.OpenRead(path);

if (sender is Button { Tag: string action })
{
    string label = action switch
    {
        "save" => "保存",
        "close" => "閉じる",
        _ => "その他"
    };
}

static bool HasItems(int count) => count > 0;
```

