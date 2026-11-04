import ast
import os
import re
from typing import List, Tuple


DIFF_FILE_PATTERN = re.compile(r"^(?:---|\+\+\+)\s+(?:a/|b/)?(.+)$", re.MULTILINE)


def extract_modified_files(patch_content: str) -> List[str]:
    """Parse unified diff headers to determine all touched file paths."""
    files = set()
    for match in DIFF_FILE_PATTERN.finditer(patch_content):
        raw_path = match.group(1).strip()
        if raw_path == "/dev/null":
            continue
        # Strip timestamp if present after tab
        clean_path = raw_path.split("\t")[0].strip()
        files.add(os.path.normpath(clean_path))
    return sorted(files)


def check_anti_tamper(modified_files: List[str], protected_paths: List[str]) -> Tuple[bool, str]:
    """
    Deterministic Gate 1: Reject patches that modify protected test files
    or harness metadata.
    """
    normalized_protected = [os.path.normpath(p) for p in protected_paths]
    for fpath in modified_files:
        for ppath in normalized_protected:
            if fpath == ppath or fpath.startswith(ppath + os.sep):
                return False, f"Tamper violation: patch modified protected path '{fpath}'"
    return True, "OK"


def check_python_ast(workspace_dir: str, modified_files: List[str]) -> Tuple[bool, str]:
    """
    Deterministic Gate 2: Parse modified Python files into ASTs prior to
    executing untrusted code in tests.
    """
    for rel_path in modified_files:
        if not rel_path.endswith(".py"):
            continue
        full_path = os.path.join(workspace_dir, rel_path)
        if not os.path.exists(full_path):
            continue
        try:
            with open(full_path, "r", encoding="utf-8") as f:
                source = f.read()
            ast.parse(source, filename=rel_path)
        except SyntaxError as exc:
            return False, f"AST SyntaxError in {rel_path} at line {exc.lineno}: {exc.msg}"
    return True, "OK"
