import argparse

from mtvis.app import app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    app.run(debug=args.debug, dev_tools_hot_reload=False, use_reloader=False)
