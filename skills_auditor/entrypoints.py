"""Branded console entry point; keep legacy package and command identities."""


def skilltrace_main() -> int:
    from .cli import main

    return main(prog="skilltrace")
