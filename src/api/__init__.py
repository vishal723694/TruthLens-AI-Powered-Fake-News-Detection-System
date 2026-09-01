"""HTTP surface for TruthLens.

This directory holds the FastAPI application (:mod:`src.api.app`), its
request/response schemas and its routers.  It only became an importable
package when per-user rate limiting was added; before that ``src/api/``
had no ``__init__.py`` and ``import src.api.app`` resolved to the
unrelated ``src/api.py`` shim instead.  Keeping this file here makes the
package path unambiguous for every caller and for the test suite.
"""
