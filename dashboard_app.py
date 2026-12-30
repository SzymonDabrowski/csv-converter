import argparse
import logging
import os

from dashboard.web import create_app


def main():
    parser = argparse.ArgumentParser(
        description="Run the local-only household finance dashboard."
    )
    parser.add_argument(
        "--database",
        default="bank_dashboard.sqlite3",
        help="Local SQLite database path (default: bank_dashboard.sqlite3)",
    )
    parser.add_argument(
        "--port", type=int, default=5000, help="Local web server port (default: 5000)"
    )
    args = parser.parse_args()
    if args.port < 1 or args.port > 65535:
        parser.error("--port must be between 1 and 65535")

    database_path = os.path.abspath(args.database)
    app = create_app(database_path)
    logging.info(
        "Starting local dashboard at http://127.0.0.1:%d using %s",
        args.port,
        database_path,
    )
    app.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
