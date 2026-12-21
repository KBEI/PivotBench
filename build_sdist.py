"""Prepare the standalone Python distribution without editing the checkout.

构建独立的 Python 发行包，保持工作目录中的源文件不变。
"""

import re
from pathlib import Path

from setuptools.command.sdist import sdist


class ProjectSdist(sdist):
    """Prepare package-specific documentation for the Python source distribution.

    为 Python 源码包准备独立的说明文件。
    """
    def make_release_tree(self, base_dir, files):
        """Build the release tree with both package READMEs and the security policy.

        生成打包目录，写入发行包的中英文说明和安全指南。
        """
        # setuptools can hard-link the checkout. Never write over linked files.
        # setuptools 可能为源文件创建硬链接，直接覆盖会改动原文件。
        docs = {"README.md", "README.zh-CN.md", "SECURITY.md"}
        super().make_release_tree(base_dir, [f for f in files if f not in docs])
        dest = Path(base_dir)
        for name in ("README.md", "README.zh-CN.md"):
            (dest / name).write_bytes((Path("docs/package") / name).read_bytes())

        # Preserve the guide locations for readers of the full project.
        # 保留指南在完整项目中的位置，方便读者查找。
        policy = Path("SECURITY.md").read_text(encoding="utf-8")
        policy = re.sub(r"\[([^\]]+)\]\((docs/content/[^/]+/safety\.md)\)", r"\1 (`\2`)", policy)
        (dest / "SECURITY.md").write_text(policy, encoding="utf-8", newline="\n")
