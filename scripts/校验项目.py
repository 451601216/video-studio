#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验视频项目的状态机、提示词占位符、参考图清单和分秒节拍表。

用法:
    python3 校验项目.py <项目目录> [--strict]

不传项目目录时，会在当前目录找唯一的 mv-*/进度.json，或当前目录自身的 进度.json。
退出码: 0 = 通过；1 = 有错误；2 = --strict 下有警告。
"""

import json
import re
import sys
from pathlib import Path

CANONICAL_MANIFEST = "【需要上传的参考图 · 按顺序】"
ALT_MANIFEST = "【参考图清单 · 按顺序上传】"
SLOT_RE = re.compile(r"\[图(\d+)·([^\]]+)\]")
INTERVAL_RE = re.compile(
    r"第\s*(\d+)\s*[–—-]\s*(\d+)\s*秒\s*[（(]\s*第\s*(\d+)\s*格\s*[）)]"
)
MEDIA_RE = re.compile(r"^(人物|场景|道具|分镜|视频)-.+-v\d+\.(png|jpg|jpeg|webp|mp4)$")

STAGE_FILES = {
    2: ("1-内容", "定稿.md"),
    3: ("2-文本", "定稿.md"),
    4: ("3-风格", "视觉风格锁.md"),
    5: ("4-人物", None),
    6: ("5-场景", "场景包.md"),
    7: ("6-道具", None),
    8: ("7-分镜", "故事骨架.md"),
    9: ("8-视频", None),
}


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.checks = 0

    def ok(self, message):
        self.checks += 1

    def warn(self, message):
        self.checks += 1
        self.warnings.append(message)

    def error(self, message):
        self.checks += 1
        self.errors.append(message)

    def print(self):
        for item in self.warnings:
            print("[警告] " + item)
        for item in self.errors:
            print("[错误] " + item)
        print(
            "检查 %d 项，错误 %d 项，警告 %d 项"
            % (self.checks, len(self.errors), len(self.warnings))
        )


def find_project(arg):
    if arg:
        return Path(arg).expanduser().resolve()
    cwd = Path.cwd().resolve()
    if (cwd / "进度.json").is_file():
        return cwd
    candidates = [p for p in sorted(cwd.glob("mv-*")) if (p / "进度.json").is_file()]
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise ValueError("当前目录及子目录没有找到 进度.json，请显式传入项目目录")
    raise ValueError("找到多个项目，请显式传入项目目录: " + ", ".join(p.name for p in candidates))


def read_text(path):
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        return ""


def parse_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    match = re.search(r"\d+", str(value or ""))
    return int(match.group()) if match else None


def parse_stage(state):
    stage = state.get("stage")
    if stage == "完成":
        return 9
    if isinstance(stage, int):
        return stage
    if isinstance(stage, str) and stage.isdigit():
        return int(stage)
    return None


def check_state(root, state, report):
    for key in ("项目", "mode", "参数确认单", "stage"):
        if key not in state:
            report.error("进度.json 缺少字段: " + key)
    if state.get("mode") not in ("手动", "自动"):
        report.error("进度.json 的 mode 必须是「手动」或「自动」")
    params_early = state.get("参数确认单") or {}
    if isinstance(params_early, dict) and not params_early.get("视频类型"):
        report.warn("参数确认单没有视频类型，无法按类型校验文本写法")

    # 兼容旧 MV 项目：旧字段只警告，不阻断；新项目应统一用「内容 / 文本 / 风格」。
    for old, new in (
        ("lyrics", "文本"),
        ("歌词", "文本"),
        ("style", "风格"),
        ("画风", "风格"),
        ("情节", "内容"),
    ):
        if old in state and new not in state:
            report.warn("进度.json 使用了旧字段 " + old + "，建议改为 " + new)

    params = state.get("参数确认单") or {}
    if not isinstance(params, dict):
        report.error("参数确认单必须是 JSON 对象")
        return
    grid = parse_int(params.get("宫格"))
    if grid not in (9, 12):
        report.error("参数确认单的宫格必须是 9 或 12，当前为: " + str(params.get("宫格")))

    total = parse_int(params.get("总时长") or state.get("总时长"))
    segments = parse_int(params.get("分段") or state.get("分段"))
    if total is None and segments is None:
        report.warn("参数确认单没有总时长和分段，无法校验段数与节拍")
    elif total is not None and segments is not None:
        expected = round(total / 15)
        if abs(segments * 15 - total) > 5 or segments != expected:
            report.error(
                "总时长 %s 秒与分段 %s 段不一致（按每段 15 秒应为 %d 段）"
                % (total, segments, expected)
            )

    stage = parse_stage(state)
    if stage is None:
        report.error("stage 必须是 1-9 的数字或「完成」")
        return
    for threshold, (directory, filename) in STAGE_FILES.items():
        if stage < threshold:
            continue
        base = root / directory
        if not base.is_dir():
            report.error("阶段 %d 应该有目录: %s/" % (threshold, directory))
        if filename and not (base / filename).is_file():
            report.error("阶段 %d 缺少定稿文件: %s/%s" % (threshold, directory, filename))
        if directory in ("4-人物", "6-道具", "8-视频") and not list(base.glob("*.md")):
            report.warn("阶段 %d 的目录 %s/ 里没有 .md 文件" % (threshold, directory))

    media_paths = state.get("素材路径") or {}
    if isinstance(media_paths, dict):
        for label, rel in media_paths.items():
            if not isinstance(rel, str) or not rel:
                continue
            if not (root / rel).exists():
                report.warn("进度.json 记录的素材不存在: %s -> %s" % (label, rel))
    else:
        report.error("素材路径必须是 JSON 对象")


def check_placeholders(root, report):
    targets = [root / "全部提示词.md"]
    for directory in ("0-立项", "1-内容", "2-文本", "3-风格", "4-人物", "5-场景", "6-道具", "7-分镜", "8-视频", "复制粘贴"):
        base = root / directory
        if base.is_dir():
            targets.extend(p for p in base.rglob("*") if p.suffix in (".md", ".txt"))
    for path in targets:
        if not path.is_file():
            continue
        text = read_text(path)
        if "{{" in text or "}}" in text:
            report.error("变量占位符未填完: " + str(path.relative_to(root)))
        if "[待出图" in text or "待出图·" in text:
            report.warn("存在待出图标记: " + str(path.relative_to(root)))
    report.ok("占位符扫描")


def check_naming(root, report):
    material = root / "素材"
    if not material.is_dir():
        return
    for path in material.rglob("*"):
        if path.name.startswith(".") or path.is_dir():
            continue
        if not MEDIA_RE.match(path.name):
            report.error(
                "素材命名不符合 <类型>-<名字>-v<版本>.<扩展名>: "
                + str(path.relative_to(root))
            )
        if "seg-" in path.name or re.search(r"[Ss]\d\d", path.name):
            report.error("分镜命名必须用「第N段」: " + str(path.relative_to(root)))
    report.ok("素材命名扫描")


def split_package(text, path, report):
    begin = text.find("复制开始")
    end = text.find("复制结束")
    if begin < 0 or end < 0 or end < begin:
        report.error("复制包缺少「复制开始 / 复制结束」分隔线: " + path.name)
        return None
    body = text[begin:end]
    body = re.sub(r"^.*?复制开始[^\n]*\n", "", body, count=1)
    outside = text[:begin] + "\n" + text[end:]
    return body, outside


def check_manifest(text, body, outside, path, report):
    body_slots = SLOT_RE.findall(body)
    if not body_slots:
        return body_slots

    heading = CANONICAL_MANIFEST
    if heading not in outside:
        if ALT_MANIFEST in outside:
            report.warn("参考图清单标题建议统一为 " + CANONICAL_MANIFEST + ": " + path.name)
            heading = ALT_MANIFEST
        else:
            report.error("提示词用了 [图N·...] 但分隔线外缺少参考图清单: " + path.name)
            return body_slots

    manifest_block = outside.split(heading, 1)[1]
    for stop in ("【复制下面", "【出图后】", "【参数建议】"):
        manifest_block = manifest_block.split(stop, 1)[0]
    manifest_slots = SLOT_RE.findall(manifest_block)

    body_nums = sorted({int(n) for n, _ in body_slots})
    manifest_nums = sorted({int(n) for n, _ in manifest_slots})
    if body_nums != manifest_nums:
        report.error(
            "参考图清单编号与正文不一致（正文 %s / 清单 %s）: %s"
            % (body_nums, manifest_nums, path.name)
        )
    if manifest_nums != list(range(1, len(manifest_nums) + 1)):
        report.error("参考图编号必须从 1 连续递增: " + path.name)

    if path.name.startswith(("4-分镜", "5-视频")):
        if not body.lstrip().startswith("【参考图】"):
            report.error("提示词正文最前面必须是【参考图】清单: " + path.name)
        else:
            first_block = body.lstrip().split("\n\n", 1)[0]
            first_nums = {int(n) for n, _ in SLOT_RE.findall(first_block)}
            if first_nums != set(body_nums):
                report.error("【参考图】块没有列全正文引用的所有图: " + path.name)
    return body_slots


def check_video(body, outside, body_slots, state, path, report):
    if "【参数建议】" not in outside:
        report.error("视频复制包缺少【参数建议】块: " + path.name)
    if "分秒节拍表" not in body:
        report.error("视频提示词缺少分秒节拍表: " + path.name)

    params = state.get("参数确认单") or {}
    segment_seconds = None
    match = re.search(r"时长\s*[：:]\s*(\d+)\s*秒", outside)
    if match:
        segment_seconds = int(match.group(1))
    if segment_seconds is None:
        report.warn("视频复制包的参数建议里没有时长秒数: " + path.name)
    grid = parse_int(params.get("宫格"))

    intervals = [(int(a), int(b), int(g)) for a, b, g in INTERVAL_RE.findall(body)]
    if not intervals:
        report.error("视频提示词的分秒节拍表格式不对，应为「第 0–3 秒（第 1 格）：...」: " + path.name)
    else:
        cursor = 0
        for start, end, panel in intervals:
            if start != cursor or end <= start:
                report.error("分秒节拍表不连续: %s，期望从 %d 秒开始" % (path.name, cursor))
                break
            cursor = end
            if grid and panel > grid:
                report.error("分秒节拍表引用了第 %d 格，超过宫格数 %d: %s" % (panel, grid, path.name))
        else:
            if segment_seconds and cursor != segment_seconds:
                report.error(
                    "分秒节拍表加总为 %d 秒，应为 %d 秒: %s"
                    % (cursor, segment_seconds, path.name)
                )
            else:
                report.ok("分秒节拍表加总: " + path.name)
        if "定格" not in body:
            report.warn("视频提示词没有写最终定格: " + path.name)

    names = [name for _, name in body_slots]
    required = ["分镜", "身份板", "场景"]
    params = state.get("参数确认单") or {}
    if state.get("道具") or parse_int(params.get("道具数")):
        required.append("道具")
    for kind in required:
        if not any(kind in name for name in names):
            report.error("视频提示词缺少「%s」参考图: %s" % (kind, path.name))


def check_copy_packages(root, state, report):
    folder = root / "复制粘贴"
    if not folder.is_dir():
        report.error("缺少 复制粘贴/ 目录")
        return
    files = sorted(folder.glob("*.txt"))
    if not files:
        report.warn("复制粘贴/ 目录里没有 .txt 文件")
    for path in files:
        text = read_text(path)
        parts = split_package(text, path, report)
        if parts is None:
            continue
        body, outside = parts
        slots = check_manifest(text, body, outside, path, report)
        if path.name.startswith("5-视频"):
            check_video(body, outside, slots, state, path, report)
    report.ok("复制包扫描（%d 个文件）" % len(files))


def check_segment_count(root, state, report):
    files = sorted((root / "7-分镜").glob("第*段-提示词.md"))
    videos = sorted((root / "8-视频").glob("第*段-提示词.md"))
    if not files and not videos:
        return
    expected = parse_int((state.get("参数确认单") or {}).get("分段"))
    if expected and files and len(files) != expected:
        report.error("分镜提示词有 %d 段，参数确认单写的是 %d 段" % (len(files), expected))
    if files and videos and len(files) != len(videos):
        report.error("分镜 %d 段、视频 %d 段，数量不一致" % (len(files), len(videos)))
    report.ok("分段数量扫描")


def validate(root, report):
    state_path = root / "进度.json"
    if not state_path.is_file():
        report.error("找不到 进度.json: " + str(root))
        return
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        report.error("进度.json 无法解析: " + str(exc))
        return
    if not isinstance(state, dict):
        report.error("进度.json 顶层必须是对象")
        return

    check_state(root, state, report)
    check_placeholders(root, report)
    check_naming(root, report)
    check_copy_packages(root, state, report)
    check_segment_count(root, state, report)


def main():
    strict = "--strict" in sys.argv[1:]
    args = [a for a in sys.argv[1:] if a != "--strict"]
    if len(args) > 1:
        print("用法: python3 校验项目.py <项目目录> [--strict]")
        return 1
    try:
        root = find_project(args[0] if args else None)
    except ValueError as exc:
        print(str(exc))
        return 1

    print("校验项目: " + str(root))
    report = Report()
    validate(root, report)
    report.print()
    if report.errors:
        return 1
    if strict and report.warnings:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
