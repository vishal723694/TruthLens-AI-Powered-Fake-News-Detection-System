import argparse

def build_parser():
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", type=str)
    return parser
