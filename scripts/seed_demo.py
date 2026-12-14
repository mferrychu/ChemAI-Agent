"""Explicitly load demo accounts and questions into an empty application database."""

import argparse
from pathlib import Path

from backend.app.storage import DEFAULT_DATABASE, database_engine, initialize_demo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    args = parser.parse_args()
    engine = database_engine(args.database)
    try:
        initialize_demo(engine, require_empty=True)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
