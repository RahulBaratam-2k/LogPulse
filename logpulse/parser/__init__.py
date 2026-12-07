"""Module 1B (Abijeeth): OpenStack log parser and normaliser.

In:  raw loghub OpenStack files in data/raw/
Out: data/processed/parsed_logs.jsonl  (one ParsedLog per line, see logpulse.schemas)

Branch: feat/openstack-parser
"""


from logpulse.parser.openstack_parser import (
    extract_http_fields,
    infer_dataset_split,
    parse_and_write_jsonl,
    parse_files_to_jsonl,
    parse_openstack_file,
    parse_openstack_lines,
)

__all__ = [
    "extract_http_fields",
    "infer_dataset_split",
    "parse_and_write_jsonl",
    "parse_files_to_jsonl",
    "parse_openstack_file",
    "parse_openstack_lines",
]
