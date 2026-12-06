import sys

from reward_collector.cli import main

argv = sys.argv[1:] or ["gui"]
raise SystemExit(main(argv))
