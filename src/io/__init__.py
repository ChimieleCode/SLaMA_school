"""
Input and output: analysis file, JSON files, validation schemas and mapping to domain objects.

Subpackages and modules: `files` (reading and writing), `schemas` (pydantic validation) and
`mappers` (validated input to domain objects).

Changes from Michele's original implementation (commit 1a29efe):
- New package: input handling was split between `model/validation/` (schemas), `src/utils.py` (JSON
  and configuration helpers) and `main_multiframe.py`; it now lives here, and pydantic and YAML
  are not imported anywhere else.
"""
