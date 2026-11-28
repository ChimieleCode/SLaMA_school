"""
Architecture tests of the import boundaries: only `src/io` reads files, pydantic and YAML.

New file, added during the refactor (not in the commit 23d2015 regression net):
- New file: replaces the tests of the import-time `config.yaml` loading, which no longer exists.
"""
import ast
import unittest

from tests.support import compat

SRC = compat.ROOT / 'src'
IO = SRC / 'io'
SETTINGS = SRC / 'settings.py'
FILES = IO / 'files.py'
ANALYSIS_SCHEMA = 'src.io.schemas.analysis'


def imported_modules(path) -> list[str]:
    modules = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ''
            modules.append(base)
            # `from src import io` imports a submodule by name
            modules.extend(f'{base}.{alias.name}' for alias in node.names)
    return modules


def is_module(name: str, package: str) -> bool:
    return name == package or name.startswith(package + '.')


def relative(path) -> str:
    return str(path.relative_to(compat.ROOT))


class ImportBoundaryTests(unittest.TestCase):

    def test_only_the_io_package_imports_pydantic_or_yaml(self):
        offenders = [
            relative(path) for path in sorted(SRC.rglob('*.py'))
            if IO not in path.parents
            and any(is_module(m, 'pydantic') or is_module(m, 'yaml') for m in imported_modules(path))
        ]
        self.assertEqual(offenders, [])

    def test_only_settings_imports_io_and_only_the_options_schema(self):
        offenders = []
        for path in sorted(SRC.rglob('*.py')):
            if IO in path.parents:
                continue
            io_imports = [m for m in imported_modules(path) if is_module(m, 'src.io')]
            if path == SETTINGS:
                io_imports = [m for m in io_imports if not is_module(m, ANALYSIS_SCHEMA)]
            if io_imports:
                offenders.append((relative(path), io_imports))
        self.assertEqual(offenders, [])

    def test_only_the_files_module_reads_files(self):
        readers = ('open(', 'read_text(', 'read_bytes(', 'json.load', 'yaml.safe_load', 'yaml.load')
        offenders = [
            relative(path) for path in sorted(SRC.rglob('*.py'))
            if path != FILES and any(reader in path.read_text() for reader in readers)
        ]
        self.assertEqual(offenders, [])

    def test_no_module_resolves_a_configuration_path(self):
        removed = ('CONFIG_PATH', 'import_configuration', 'MNINTConfig', 'config.yaml')
        offenders = [
            (relative(path), name) for path in sorted(SRC.rglob('*.py')) for name in removed
            if name in path.read_text()
        ]
        self.assertEqual(offenders, [])


if __name__ == '__main__':
    unittest.main()
