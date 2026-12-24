# 用例树与报告示例 / Examples

从仓库根目录运行。Run from the repository root with fresh output paths.

```sh
mkdir -p output
tool=skills/test-design/scripts/render_tree.py
python3 "$tool" examples/shopping-cart/tree.json output/cart.json --format json
python3 "$tool" output/cart.json output/report.md --junit examples/shopping-cart/sample.xml --format md
python3 "$tool" examples/shopping-cart/tree.json output/selected.json --format json --selection examples/shopping-cart/selection.json
python3 "$tool" examples/shopping-cart/revised.json output/review.html --format html --previous output/selected.json --lang en
```

- `cases` 中每条用例用稳定编号 `id` 关联。`path` 顺序为可选功能、行为、因子。Keep a stable case ID. Paths use an optional feature, a behavior and a factor.
- `checks` 按名称和适用编号关联，`optional` 表示选做，`blocked` 写明环境限制。Check names are stable keys. Give each case a required check.
- `--selection` 使用页面导出的选择，包含裁剪原因。树版本不同会拒绝导入。Apply an exported selection to its matching tree first. Compare the next revision with that saved tree.
- `--previous` 保留未变用例的裁剪决定和旧证据，变更编号需复核。Inherited evidence is historical. Check the environment, code and test assumptions before reusing any decision.
- `--junit` 使用验证项中 `tests` 从编号到 `classname.name` 的映射。重名需消歧，跳过不算通过。Match the exact test identifier, including any parameter suffix. Only import the intended run. For other frameworks use `--results` with an array of records as below.

```json
[{"id":"Q1","check":"Cart limits","status":"pass","evidence":"Cart.over"}]
```

Supported states are `pass`, `fail`, `skip` and `blocked`. Never put secrets in the evidence. See [tree.md](../skills/test-design/references/tree.md) for the complete conventions.
