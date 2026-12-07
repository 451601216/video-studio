#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""video-studio 脚本自检，只用 Python 标准库。

用法: python3 自检.py
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEW_PROJECT = ROOT / "scripts" / "新建项目.py"
VALIDATE = ROOT / "scripts" / "校验项目.py"

PARAM = {
    "视频类型": "MV / 音乐视频",
    "总时长": "60 秒",
    "分段": "4 段 × 15 秒",
    "文本行数": "5-6 行",
    "语言人声": "中文女声",
    "宫格": 12,
    "人物数": 1,
    "场景数": 1,
    "道具数": 1,
    "画布": "通用",
}


def run(script, *args):
    return subprocess.run(
        [sys.executable, str(script)] + [str(a) for a in args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def make_package(path, body, refs, video=False):
    lines = ["=" * 40, "用途：测试", "目标：图像模型 · 16:9", "=" * 40, ""]
    if video:
        lines += [
            "【参数建议】",
            "  分辨率：480p（推荐起步）",
            "  时长：15 秒　｜　画幅：16:9",
            "",
        ]
    lines.append("【需要上传的参考图 · 按顺序】")
    for i, ref in enumerate(refs, 1):
        lines.append("  第%d张  %s" % (i, ref))
    lines += ["", "【复制下面两条分隔线之间的内容】", "──────── 复制开始 ────────"]
    lines.append(body)
    lines += ["──────── 复制结束 ────────", "", "【出图后】", "  存成：测试-v1.png", "  放进：素材/人物/"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class ScriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.target = self.base / "目标"
        self.target.mkdir()
        self.param_file = self.base / "参数单.json"
        self.param_file.write_text(json.dumps(PARAM, ensure_ascii=False), encoding="utf-8")
        self.project = self.target / "mv-雨天便利店"

    def tearDown(self):
        self.tmp.cleanup()

    def create_project(self):
        result = run(NEW_PROJECT, self.target, "雨天便利店", "--参数单", self.param_file)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_new_project_creates_structure_and_state(self):
        self.create_project()
        self.assertTrue((self.project / "进度.json").is_file())
        self.assertTrue((self.project / "模板" / "07-分镜.md").is_file())
        self.assertTrue((self.project / "1-内容").is_dir())
        self.assertTrue((self.project / "2-文本").is_dir())
        self.assertTrue((self.project / "3-风格").is_dir())
        state = json.loads((self.project / "进度.json").read_text(encoding="utf-8"))
        self.assertEqual(state["stage"], 1)
        self.assertEqual(state["mode"], "手动")
        self.assertEqual(state["参数确认单"]["宫格"], 12)
        self.assertEqual(state["参数确认单"]["分段"], "4 段 × 15 秒")
        for key in ("内容", "文本", "风格"):
            self.assertIn(key, state)
        for key in ("lyrics", "style", "歌词", "画风", "情节"):
            self.assertNotIn(key, state)

    def test_non_mv_project_keeps_video_type(self):
        params = dict(PARAM)
        params.update({"视频类型": "广告片 / 宣传片", "总时长": "30 秒", "分段": "2 段 × 15 秒", "宫格": 9})
        self.param_file.write_text(json.dumps(params, ensure_ascii=False), encoding="utf-8")
        self.create_project()
        state = json.loads((self.project / "进度.json").read_text(encoding="utf-8"))
        self.assertEqual(state["参数确认单"]["视频类型"], "广告片 / 宣传片")
        self.assertEqual(state["参数确认单"]["宫格"], 9)
        result = run(VALIDATE, self.project)
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_new_project_refuses_existing_directory(self):
        self.create_project()
        result = run(NEW_PROJECT, self.target, "雨天便利店")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("拒绝覆盖", result.stdout)

    def test_new_project_rejects_bad_mode(self):
        result = run(NEW_PROJECT, self.target, "雨天便利店", "--模式", "随便")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("参数错误", result.stdout)

    def test_validator_passes_fresh_project(self):
        self.create_project()
        result = run(VALIDATE, self.project)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("错误 0 项", result.stdout)

    def test_validator_detects_placeholder(self):
        self.create_project()
        folder = self.project / "复制粘贴"
        make_package(folder / "1-人物-林夏.txt", "风格：{{风格描述}}", [])
        result = run(VALIDATE, self.project)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("变量占位符未填完", result.stdout)

    def test_validator_detects_manifest_mismatch(self):
        self.create_project()
        folder = self.project / "复制粘贴"
        body = "【参考图】\n[图1·便利店场景] —— 场景锚点。\n[图2·林夏身份板] —— 身份锁。"
        make_package(
            folder / "4-分镜-第1段.txt",
            body,
            ["[图1·便利店场景]    场景-便利店-v1.png"],
        )
        result = run(VALIDATE, self.project)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("参考图清单编号与正文不一致", result.stdout)

    def test_validator_detects_timeline_gap(self):
        self.create_project()
        folder = self.project / "复制粘贴"
        refs = [
            "[图1·第1段分镜]    分镜-第1段-v1.png",
            "[图2·林夏身份板]    人物-林夏-v1.png",
            "[图3·便利店场景]    场景-便利店-v1.png",
            "[图4·湿伞道具]      道具-湿伞-v1.png",
        ]
        body = "\n".join(
            [
                "【参考图】",
                "[图1·第1段分镜] —— 视觉叙事来源。",
                "[图2·林夏身份板] —— 身份锁。",
                "[图3·便利店场景] —— 空间基准。",
                "[图4·湿伞道具] —— 器形锁。",
                "",
                "分秒节拍表（共 15 秒，跟着故事板格子走）：",
                "第 0–3 秒（第 1 格）：林夏把伞立在空凳上；",
                "第 6–15 秒（第 5 格）：定格。",
            ]
        )
        make_package(folder / "5-视频-第1段.txt", body, refs, video=True)
        result = run(VALIDATE, self.project)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("分秒节拍表不连续", result.stdout)

    def test_validator_warns_on_legacy_state_keys(self):
        self.create_project()
        path = self.project / "进度.json"
        state = json.loads(path.read_text(encoding="utf-8"))
        state["lyrics"] = state.pop("文本")
        state["style"] = state.pop("风格")
        path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        result = run(VALIDATE, self.project, "--strict")
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("旧字段 lyrics", result.stdout)
        self.assertIn("旧字段 style", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
