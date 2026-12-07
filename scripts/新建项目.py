#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在用户指定的目标文件夹里建好视频项目骨架。

用法:
    python3 新建项目.py <目标目录> <项目名> [--模式 手动|自动] [--参数单 参数.json]

参数单是可选的 JSON 文件，内容为阶段 0 已确认的参数，例如：
    {
      "视频类型": "MV / 音乐视频",
      "总时长": "60 秒",
      "分段": "4 段 × 15 秒",
      "文本行数": "5-6 行",
      "语言人声": "中文女声",
      "宫格": 12,
      "人物数": 1,
      "场景数": 2,
      "道具数": 1,
      "画布": "通用"
    }

会创建 <目标目录>/mv-<项目名>/ 下的全套目录、进度.json、全部提示词.md，
并把本 skill 的参考文件和使用说明复制进项目。
"""

import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

DIRS = [
    "模板",
    "0-立项",
    "1-内容",
    "2-文本",
    "3-风格",
    "4-人物",
    "5-场景",
    "6-道具",
    "7-分镜",
    "8-视频",
    "复制粘贴",
    "素材/人物",
    "素材/场景",
    "素材/道具",
    "素材/分镜",
    "素材/视频",
    "素材/调用记录",
]

PARAM_FIELDS = (
    "视频类型",
    "总时长",
    "分段",
    "文本行数",
    "语言人声",
    "宫格",
    "人物数",
    "场景数",
    "道具数",
)


def slugify(name: str) -> str:
    """保留中文，空格和路径分隔符换成连字符。"""
    name = re.sub(r'[\s/\\:*?"<>|]+', "-", name.strip())
    return re.sub(r"-{2,}", "-", name).strip("-") or "未命名"


def parse_args(argv):
    """解析参数，返回 (target, project_name, mode, param_file, error)。"""
    args = list(argv)
    mode = "手动"
    param_file = None

    if "--模式" in args:
        i = args.index("--模式")
        if i + 1 >= len(args) or args[i + 1] not in ("手动", "自动"):
            return None, None, None, None, "--模式 后面必须是「手动」或「自动」"
        mode = args[i + 1]
        args = args[:i] + args[i + 2:]

    if "--参数单" in args:
        i = args.index("--参数单")
        if i + 1 >= len(args):
            return None, None, None, None, "--参数单 后面必须是 JSON 文件路径"
        param_file = args[i + 1]
        args = args[:i] + args[i + 2:]

    if args and args[0].startswith("--"):
        return None, None, None, None, "未知参数: " + args[0]
    if len(args) != 2:
        return None, None, None, None, "需要两个位置参数: <目标目录> <项目名>"

    return args[0], args[1], mode, param_file, None


def load_params(param_file):
    """读取并校验参数单，返回 (params, error)。"""
    if param_file is None:
        return {}, None

    path = Path(param_file).expanduser().resolve()
    if not path.is_file():
        return None, "参数单不存在: " + str(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, "参数单不是合法 JSON: " + str(exc)
    if not isinstance(data, dict):
        return None, "参数单顶层必须是 JSON 对象"

    allowed = set(PARAM_FIELDS) | {"画布"}
    unknown = sorted(set(data) - allowed)
    if unknown:
        return None, "参数单有未知字段: " + ", ".join(unknown)

    grid = data.get("宫格")
    if grid is not None and grid not in (9, 12, "9", "12"):
        return None, "宫格只能是 9 或 12"
    for field in ("人物数", "场景数", "道具数"):
        value = data.get(field)
        if value is not None and (not isinstance(value, int) or value < 0):
            return None, field + " 必须是非负整数"
    return data, None


def main() -> int:
    target_arg, project_name, mode, param_file, error = parse_args(sys.argv[1:])
    if error:
        print("参数错误: " + error)
        print(__doc__)
        return 1

    extra, error = load_params(param_file)
    if error:
        print("参数单错误: " + error)
        return 1

    target = Path(target_arg).expanduser().resolve()
    if not target.is_dir():
        print("目标目录不存在: " + str(target))
        print("请先确认用户要把项目放在哪里，不要自行创建。")
        return 1

    project_name = slugify(project_name)
    root = target / ("mv-" + project_name)
    if root.exists():
        print("项目目录已存在，拒绝覆盖: " + str(root))
        print("请改为读取它的 进度.json 续做，不要覆盖。")
        return 1

    params = {field: "" for field in PARAM_FIELDS}
    params.update({k: v for k, v in extra.items() if k in PARAM_FIELDS})
    if params["视频类型"] == "":
        params["视频类型"] = "MV / 音乐视频"
    if params["宫格"] == "":
        params["宫格"] = 12
    if params["道具数"] == "":
        params["道具数"] = 1

    for d in DIRS:
        (root / d).mkdir(parents=True, exist_ok=False)

    skill_root = Path(__file__).resolve().parent.parent
    refs = skill_root / "references"
    if refs.is_dir():
        for f in sorted(refs.glob("*.md")):
            shutil.copy2(f, root / "模板" / f.name)
    guide = skill_root / "使用说明.md"
    if guide.is_file():
        shutil.copy2(guide, root / "使用说明.md")

    state = {
        "项目": project_name,
        "创建时间": datetime.now().isoformat(timespec="seconds"),
        "mode": mode,
        "画布": extra.get("画布", ""),
        "stage": 1,
        "当前阶段": "内容方向",
        "brief": "",
        "参数确认单": params,
        "内容": None,
        "文本": None,
        "风格": None,
        "人物": [],
        "场景": [],
        "道具": [],
        "分段": [],
        "素材路径": {},
        "阶段历史": [],
    }
    (root / "进度.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    (root / "全部提示词.md").write_text(
        "# " + project_name + " · 全套提示词\n\n"
        "| 阶段 | 对象 | 提示词 | 复制包 | 产出图 | 状态 |\n"
        "|---|---|---|---|---|---|\n"
        "| 内容 | — | — | — | — | ⬜ 未开始 |\n",
        encoding="utf-8",
    )
    (root / "素材" / "调用记录" / ".keep").write_text("", encoding="utf-8")

    print("项目已创建: " + str(root))
    print("模式: " + mode)
    print("参数确认单: " + json.dumps(params, ensure_ascii=False))
    print("\n当前阶段: 1 · 内容方向")
    print("下一步: 读 references/01-内容大纲.md，给用户三个内容方向选。")
    print("提醒: 参数确认单应已在阶段 0 核对过，把结果写进 参数确认单.json 并传入 --参数单。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
