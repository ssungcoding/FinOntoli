"""Build the private, reproducible retrieval index: python -m finontoli.index."""
import json
from .retrieval import prepare
if __name__ == "__main__":
    print(json.dumps(prepare(),ensure_ascii=False,indent=2))
