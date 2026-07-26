"""便捷入口：等同于 `python -m acb.cli`，便于直接双击/调用。"""

import sys

from acb.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
