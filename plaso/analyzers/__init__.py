"""This file imports Python modules that register analyzers."""

from plaso.analyzers import hashing_analyzer

try:
    from plaso.analyzers import yara_analyzer
except ImportError:
    pass
