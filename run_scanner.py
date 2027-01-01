#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_scanner.py — CLI del Scanner
=================================
Uso:
  python run_scanner.py
  python run_scanner.py --config scanner_config.yaml --exchange binance
  python run_scanner.py --symbols BTC,SOL,DOGE
"""
from __future__ import annotations
import argparse
import sys
from scanner_engine import run_scan


def main():
    ap = argparse.ArgumentParser(prog="run_scanner.py")
    ap.add_argument("--config", default="scanner_config.yaml")
    ap.add_argument("--exchange", default="auto",
                    help="auto|binance|bybit|okx")
    ap.add_argument("--symbols", default="",
                    help="csv de símbolos a filtrar (vacío=todos)")
    ap.add_argument("--output-dir", default=None)
    args = ap.parse_args()

    symbols_filter = None
    if args.symbols:
        symbols_filter = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]

    try:
        run_scan(
            config_path=args.config,
            exchange=args.exchange,
            output_dir=args.output_dir,
            symbols_filter=symbols_filter,
        )
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
