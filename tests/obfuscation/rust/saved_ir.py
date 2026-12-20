"""Locate the rustc save-temps bitcode left by a Cargo build.

A stock Rust toolchain writes the per-codegen-unit ``*.rcgu.bc`` files next to
the crate artifacts in ``<target>/<host>/release/deps``. The packaged Rust 1.99
toolchain used in CI (stock rustc linked against this fork's LLVM) leaves the
same files for a *direct* rustc invocation, but for a *Cargo* build it does not
always place them in that exact ``deps`` directory. The Cargo regression gates
therefore look in ``deps`` first and then fall back to a recursive search of
the whole target directory. The companion save-temps files
(``*.rcgu.no-opt.bc``, ``*.rcgu.thin-lto-after-pm.bc``, ``*.rcgu.o`` ...) sit
next to each ``*.rcgu.bc`` wherever it lands, so callers keep using
``Path.with_name``/``Path.with_suffix`` relative to the returned paths.

On a miss the full bitcode/object tree is printed so CI shows exactly what the
toolchain emitted and where.
"""

import re
import sys
from pathlib import Path

# rustc's transient working directories (created via mkdtemp) are named
# "rustc" followed by random alphanumerics, e.g. "rustcBBz1xK". During
# ThinLTO they briefly hold copies of crate rlibs and stray objects. They are
# not the canonical build output, so exclude anything inside one. Real crate
# directories use hyphens/underscores ("rust-obf-lto-app", "rust-toolchain")
# and never match this pattern.
_RUSTC_TMP = re.compile(r"^rustc[A-Za-z0-9]+$")


def _in_rustc_tmp(path, search_root):
    return any(_RUSTC_TMP.match(part)
               for part in path.relative_to(search_root).parts)

# Dump the full target layout only once per process, so a suite that builds
# many variants does not flood the log.
_DUMPED = False


def dump_layout(search_root, *, force=False):
    """Print every *.bc/*.o/*.rlib path under the target, once per process."""
    global _DUMPED
    if _DUMPED and not force:
        return
    _DUMPED = True
    search_root = Path(search_root)
    print(f"[saved_ir] ===== target layout under {search_root} =====",
          file=sys.stderr)
    if not search_root.is_dir():
        print("[saved_ir]   (target directory does not exist)", file=sys.stderr)
        return
    emitted = [p for p in sorted(search_root.rglob("*"))
               if p.is_file() and (p.suffix in (".bc", ".o", ".obj", ".rlib")
                                   or p.name.endswith(".rcgu.bc"))]
    if emitted:
        for path in emitted:
            print("[saved_ir]   " + str(path.relative_to(search_root)),
                  file=sys.stderr)
    else:
        print("[saved_ir]   (no *.bc/*.o/*.obj/*.rlib files anywhere)",
              file=sys.stderr)
    print("[saved_ir] ===== end layout =====", file=sys.stderr)


def find_crate_files(search_root, deps, pattern):
    """Return sorted paths matching ``pattern`` for a Cargo build.

    The packaged fork toolchain leaves intermediate crate artifacts (rlibs,
    ``*.rcgu.bc``, ``*.rcgu.o`` ...) under ``<target>/<host>/release/build/<pkg>/
    <hash>/out`` instead of the standard ``<target>/<host>/release/deps``. Look
    in ``deps`` first and then fall back to a recursive search under
    ``search_root``; dump the full layout once on a total miss.
    """
    search_root = Path(search_root)
    deps = Path(deps)
    hits = sorted(deps.glob(pattern))
    if not hits:
        hits = sorted(p for p in search_root.rglob(pattern)
                      if not _in_rustc_tmp(p, search_root))
        dump_layout(search_root)
        if hits:
            print(f"[saved_ir] {pattern} found outside {deps.name}/ at "
                  f"{hits[0].parent.relative_to(search_root)} "
                  f"({len(hits)} files)", file=sys.stderr)
    return hits


def find_rcgu_bitcode(search_root, deps):
    """Return sorted ``*.rcgu.bc`` paths for a Cargo build (see find_crate_files)."""
    return find_crate_files(search_root, deps, "*.rcgu.bc")
