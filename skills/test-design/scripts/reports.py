"""按需处理版本变化、执行证据和文本报告。不运行测试。"""
import html
import xml.etree.ElementTree as ET


def defaults(data):
    return [dict(name=c["name"], ids=rec) if isinstance(rec, list) else c["name"]
            for c in data["checks"] if not c.get("blocked")
            and (rec := c.get("recommended", not c.get("optional")))]


def selection(data):
    """同一用例在不同验证项中的选择互相独立。"""
    checks = {c["name"]: c for c in data["checks"] if not c.get("blocked")}
    selected = {}
    for item in data.get("selected", defaults(data)):
        name = item if isinstance(item, str) else item["name"]
        if name in checks:
            selected[name] = set(checks[name]["ids"] if isinstance(item, str) else item["ids"])
    return selected


def carry(data, old):
    if data["root"] != old["root"]:
        raise ValueError("Different test targets")
    before = {c["id"]: c for c in old["cases"]}
    after = {c["id"]: c for c in data["cases"]}
    fields = ("path", "title", "pre", "flow", "steps", "expect", "group", "value", "also", "method")
    def checks_for(tree, cid):
        return {c["name"]: (c.get("method"), c.get("tests", {}).get(cid), c.get("blocked"),
                            c.get("optional", False)) for c in tree["checks"] if cid in c["ids"]}

    def same(cid):
        return (data.get("scope") == old.get("scope") and
                checks_for(data, cid) == checks_for(old, cid) and
                all(after[cid].get(k) == before[cid].get(k) for k in fields))
    stable = {i for i in before.keys() & after.keys() if same(i)}
    changes = {"added": sorted(after.keys() - before.keys()),
               "removed": sorted(before.keys() - after.keys()),
               "changed": sorted((before.keys() & after.keys()) - stable), "review": []}
    # 只继承未变用例的裁剪决定。新树中的明确调整优先。
    explicit = {i for cut in data["cuts"] for i in cut["ids"]}
    for cut in old["cuts"]:
        ids = [i for i in cut["ids"] if i in stable and i not in explicit]
        if ids:
            data["cuts"].append(dict(cut, ids=ids))
        changes["review"].extend(i for i in cut["ids"] if i in changes["changed"])
    # 推荐或理由变化不覆盖用户的选择。范围或验证方式变化时重新选择。
    if "selected" not in data and "selected" in old:
        prior = {c["name"]: set(c["ids"]) for c in old["checks"]}
        unchanged = {c["name"] for c in data["checks"] if prior.get(c["name"]) == set(c["ids"])}
        data["selected"] = []
        for item in old["selected"]:
            name = item if isinstance(item, str) else item["name"]
            ids = prior[name] if isinstance(item, str) else item["ids"]
            if name in unchanged and stable.issuperset(ids):
                data["selected"].append(item)
    data["changes"] = changes
    # 历史证据只作参考。需显式导入本轮结果。
    for row in data["cases"]:
        for key in ("actual", "status", "evidence"):
            row.pop(key, None)
    data.pop("results", None)
    prior_runs = {(r["id"], r["check"]): r for key in ("history", "results")
                  for r in old.get(key, []) if r["id"] in stable}
    data["history"] = list(prior_runs.values())


def junit(path, data):
    if path.stat().st_size > 16_000_000:
        raise ValueError("Split JUnit reports larger than 16 MB")
    raw = path.read_bytes()
    if b"<!DOCTYPE" in raw.upper() or b"\0" in raw:
        raise ValueError("Expected a small UTF-8 JUnit file without DTD")
    try:
        suite = ET.fromstring(raw.decode("utf-8"))
    except ET.ParseError as exc:
        raise ValueError("Invalid JUnit XML") from exc
    found = {}
    for case in suite.iter("testcase"):
        key = ".".join(filter(None, [case.get("classname"), case.get("name")]))
        status = ("fail" if any(n.tag in ("failure", "error") for n in case)
                  else "skip" if case.find("skipped") is not None else "pass")
        found[key] = status if key not in found else None
    records = []
    for check in data["checks"]:
        for cid, key in check.get("tests", {}).items():
            if key not in found:
                continue
            if not found[key]:
                raise ValueError("Ambiguous JUnit test: " + key)
            records.append(dict(id=cid, check=check["name"], evidence=key, status=found[key]))
    if not records:
        raise ValueError("No mapped JUnit tests")
    return records


def outcomes(data):
    """按用例去重。任何失败优先，已选及必要项全部通过才算通过。"""
    selected = selection(data)
    omitted = {i for cut in data["cuts"] for i in cut["ids"]}
    stats = dict(designed=len(data["cases"]), kept=len(data["cases"])-len(omitted),
                 planned=0, executed=0, passed=0, failed=0, partial=0, unverified=0)
    states = {}
    for row in data["cases"]:
        cid = row["id"]
        if cid in omitted:
            states[cid] = "cut"
            continue
        items = [c for c in data["checks"] if cid in c["ids"]]
        plan = {name for name, ids in selected.items() if cid in ids}
        needed = plan | {c["name"] for c in items if not c.get("optional")}
        stats["planned"] += bool(plan)
        actual = {r["check"]: r["status"] for r in data.get("results", []) if r["id"] == cid}
        passed = {k for k,v in actual.items() if v == "pass"}
        state = ("failed" if "fail" in actual.values() else "passed" if needed <= passed
                 else "partial" if passed else "unverified")
        states[cid] = state
        stats[state] += 1
        stats["executed"] += state != "unverified"
    return stats, states


def markdown(data):
    def esc(value):
        return html.escape(str(value)).replace("\n", " ").replace("|", "&#124;").replace("[","&#91;")
    stats, states = outcomes(data)
    active = selection(data)
    planned = set().union(*active.values())
    lines = ["# " + esc(data["root"]), esc(data.get("scope","")),
             f"Pruned {stats['designed']-stats['kept']} · Outside this run {stats['kept']-stats['planned']}",
             " · ".join(f"{k} {v}" for k,v in stats.items()), ""]
    for row in data["cases"]:
        lines.append("## " + esc(" / ".join(row["path"] + [row["id"],row["title"]])))
        lines.append("**" + states[row["id"]] + "**" +
                     (" · Outside this run" if row["id"] not in planned and states[row["id"]] != "cut" else ""))
        for key in ("pre","flow","steps","expect","method","actual","status","evidence"):
            if key in row:
                lines.append("- " + key + " — " + esc(row[key]))
        for r in data.get("results", []):
            if r["id"] == row["id"]:
                lines.append("- " + esc(" · ".join([r["check"],r["status"],r["evidence"]])))
        lines.append("")
    lines.extend(["| Selected | Check | Level | Method | IDs | Details |","|---|---|---|---|---|---|"])
    for c in data["checks"]:
        ids = [i for i in c["ids"] if states[i] != "cut"]
        if ids:
            picked = [i for i in ids if i in active.get(c["name"], ())]
            mark = "✓" if picked == ids else ", ".join(picked)
            rec = c.get("recommended")
            suggested = [i for i in ids if i in rec] if isinstance(rec, list) else ids if rec else []
            label = c["name"]
            if suggested and not c.get("blocked"):
                label += " (Recommended)" if suggested == ids else " (Recommended: " + ", ".join(suggested) + ")"
            lines.append("| " + " | ".join(map(esc,[mark,label,c.get("level",""),
                         c.get("method",""),", ".join(ids),c.get("blocked",c["detail"])]))+" |")
    lines.append("")
    for cut in data["cuts"]:
        lines.append("- Cut " + esc(", ".join(cut["ids"]) + " — " + cut["reason"]))
    return "\n".join(lines)+"\n"
