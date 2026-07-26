"""构建阶段模块：codex-cli / codex-desktop / rj-codex。

导入各模块以触发 @register 装饰器完成注册。
"""

from .adapters import available_steps, run_steps  # noqa: F401
from .codex_cli_builder import CodexCliBuilder  # noqa: F401
from .codex_desktop_fetcher import CodexDesktopFetcher  # noqa: F401
from .rj_codex_builder import RjCodexBuilder  # noqa: F401
