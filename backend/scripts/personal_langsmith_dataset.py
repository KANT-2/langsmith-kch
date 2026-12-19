"""Versioned synthetic evaluation dataset; explicit upload only."""

import argparse
import hashlib
import json
import os
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures/personal"


def dataset_rows():
    inputs = json.loads((FIXTURES / "inputs.json").read_text())
    expected = json.loads((FIXTURES / "expected_plans.json").read_text())
    if inputs.keys() != expected.keys():
        raise ValueError("fixture mismatch")
    return [
        {"inputs": {"case_id": key, "facts": value}, "outputs": expected[key]}
        for key, value in inputs.items()
    ]


def dataset_name(rows):
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    return "keepay-personal-synthetic-" + digest[:16]


def upload():
    """Create (or verify) the versioned dataset; returns name, id and count."""
    if not (os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY")):
        raise RuntimeError("LangSmith key required")
    from langsmith import Client

    rows = dataset_rows()
    name = dataset_name(rows)
    client = Client()
    if client.has_dataset(dataset_name=name):
        dataset = client.read_dataset(dataset_name=name)
        existing = list(client.list_examples(dataset_id=dataset.id))
        if len(existing) != len(rows):
            raise ValueError("existing dataset differs from versioned fixture")
    else:
        dataset = client.create_dataset(name, description="Synthetic PM policy evaluation")
        client.create_examples(
            dataset_id=dataset.id,
            inputs=[r["inputs"] for r in rows],
            outputs=[r["outputs"] for r in rows],
        )
    return {"dataset": name, "dataset_id": str(dataset.id), "count": len(rows), "uploaded": True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--upload", action="store_true")
    args = parser.parse_args()
    rows = dataset_rows()
    name = dataset_name(rows)
    if args.upload:
        if not (os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY")):
            parser.error("LangSmith key required")
        print(json.dumps(upload()))
        return
    print(json.dumps({"dataset": name, "count": len(rows), "uploaded": args.upload}))


if __name__ == "__main__":
    main()
