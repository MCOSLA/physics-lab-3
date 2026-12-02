import sys

import tools
from scenes import load_config


def main():
    args = sys.argv[1:]
    if args:
        cfg = load_config()
        if "--determinism" in args:
            tools.check_determinism(cfg)
        if "--bench" in args:
            tools.benchmark(cfg)
        if "--hz" in args:
            tools.hz_experiment(cfg)
        return
    from app import App
    App().run()


if __name__ == "__main__":
    main()
