"""Clang C++17 analysis package."""

from .adapter import ClangCpp17Analyzer, ClangUnavailableError
from .discovery import ClangToolchainInfo, discover_clang_toolchain
from .models import (
    CompilerDiagnostic,
    ParsedASTNode,
    ParsedCFGBlock,
    ParsedCFGEdge,
    ParsedFunction,
    ParsedFunctionCFG,
    ParsedParameter,
    StructuralAnalysisResult,
)

__all__ = [
    "ClangCpp17Analyzer",
    "ClangUnavailableError",
    "ClangToolchainInfo",
    "discover_clang_toolchain",
    "CompilerDiagnostic",
    "ParsedASTNode",
    "ParsedCFGBlock",
    "ParsedCFGEdge",
    "ParsedFunction",
    "ParsedFunctionCFG",
    "ParsedParameter",
    "StructuralAnalysisResult",
]
