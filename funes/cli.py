"""Command-line entry point for Funes."""

from argparse import ArgumentParser


def cli() -> None:
    parser = ArgumentParser(
        prog="funes", description="Holder extraction is not implemented yet."
    )
    parser.parse_args()
    parser.print_help()
