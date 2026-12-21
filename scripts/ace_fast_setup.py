"""Build separate Metal music CLIs with pipelined reads and a synth-only fallback."""
from pathlib import Path
import os
import platform
import shutil
import subprocess
import tempfile

ACE = Path(__file__).resolve().parents[1] / ".tools" / "ace"
WORK = ACE / "fast"
REVISION = "dea01b490beb0a58dfd6d4b8d37bfb8392236176"

# GGUF ordinarily maps weights, then copies every tensor into a Metal allocation.
# Restrict the read-ahead path to the original, unmodified file-backed tensors.
# Staging conversions, LoRAs, exceptional reads and other backends retain the
# upstream implementation. Each worker owns one bounded staging area.
FAST = r"""
#if defined(__APPLE__) && defined(__aarch64__)
    if (wctx->fast_fd >= 0 && !strncmp(ggml_backend_name(backend), "MTL", 3) &&
        !getenv("GGML_METAL_SHARED_BUFFERS_DISABLE") && !getenv("ACE_SERIAL_LOAD")) {
        constexpr size_t block = 4*1024*1024;
        struct Slice { ggml_tensor * t; size_t dst, file, length; };
        std::vector<Slice> work;
        const uintptr_t base = (uintptr_t) wctx->fast_map;
        for (const auto & pc : wctx->pending) {
            const uintptr_t from = (uintptr_t) pc.src - base;
            total += pc.nbytes;
            if (from > wctx->fast_size || pc.nbytes > wctx->fast_size - from || pc.nbytes < 65536) {
                ggml_backend_tensor_set(pc.tensor, pc.src, pc.offset, pc.nbytes);
                continue;
            }
            for (size_t offset = 0; offset < pc.nbytes; offset += block) {
                work.push_back({pc.tensor, pc.offset + offset, from + offset, std::min(block, pc.nbytes-offset)});
            }
        }
        std::sort(work.begin(), work.end(), [](const Slice & a, const Slice & b) {return a.file < b.file;});
        std::atomic<size_t> next{0};
        auto stream = [&]() {
            auto buf = std::make_unique<uint8_t[]>(block);
            for (;;) {
                size_t i = next.fetch_add(1);
                if (i >= work.size()) break;
                auto & s = work[i];
                ssize_t n = pread(wctx->fast_fd, buf.get(), s.length, (off_t)s.file);
                auto src = n == (ssize_t)s.length ? buf.get() : wctx->fast_map + s.file;
                ggml_backend_tensor_set(s.t, src, s.dst, s.length);
            }
        };
        std::thread workers[3];
        for (auto & t : workers) t = std::thread(stream);
        stream();
        for (auto & t : workers) t.join();
        fprintf(stderr, "[Fast] streamed %zu slices\n", work.size());
        wctx->pending.clear();
        wctx->staging.clear();
        return true;
    }
#endif
"""


def patch(src):
    weights = src / "src" / "weight-ctx.h"
    loader = src / "src" / "gguf-weights.h"
    text = weights.read_text()
    text = text.replace("#include <vector>", """#include <vector>
#include <algorithm>
#include <atomic>
#include <cstring>
#include <thread>
#include <unistd.h>""")
    text = text.replace("struct WeightCtx {", """struct WeightCtx {
    int fast_fd = -1;
    const uint8_t * fast_map = nullptr;
    size_t fast_size = 0;""")
    text = text.replace("    size_t total = 0;", "    size_t total = 0;\n"+FAST)
    weights.write_text(text)
    text = loader.read_text()
    key = "    wctx->pending.push_back({ tensor, data, nbytes, 0 });"
    if text.count(key) != 1:
        raise RuntimeError("ACE loader revision mismatch")
    loader.write_text(text.replace(key, """    wctx->fast_fd = gf.fd;
    wctx->fast_map = gf.mapping;
    wctx->fast_size = gf.file_size;
""" + key))


def main():
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise SystemExit("This optimization requires Apple Silicon.")
    original = ACE / "source"
    if subprocess.check_output(["git", "-C", original, "rev-parse", "HEAD"], text=True).strip() != REVISION:
        raise SystemExit("Unexpected acestep.cpp revision.")
    src = WORK / "src"
    build = WORK / "build"
    if not (ACE / "build" / "ace-lm").is_file():
        raise SystemExit("Prepare the ordinary ACE-Step CLI first.")
    shutil.copytree(original, src, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git"))
    patch(src)
    env = dict(os.environ, PATH=str(ACE/"build-env"/"bin")+os.pathsep+os.environ["PATH"])
    subprocess.run(["cmake", "-S", src, "-B", build, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                    "-DGGML_METAL=ON", "-DGGML_METAL_EMBED_LIBRARY=ON", "-DBUILD_SHARED_LIBS=OFF"], check=True, env=env)
    subprocess.run(["cmake", "--build", build, "--target", "ace-lm", "ace-synth", "-j4"], check=True, env=env)
    link_pair()


def link_pair():
    for folder, lm in [("synth-only", ACE), ("bin", WORK)]:
        target = WORK / folder
        target.mkdir(exist_ok=True)
        for name, root in [("ace-lm", lm), ("ace-synth", WORK)]:
            exe = root / "build" / name
            if not os.access(exe, os.X_OK):
                raise SystemExit(f"Missing executable {exe}")
            path = target / name
            if path.is_symlink() and path.resolve() == exe.resolve():
                continue
            if path.exists() and not path.is_symlink():
                raise SystemExit(f"Refusing to replace non-symlink {path}")
            with tempfile.TemporaryDirectory(dir=target) as tmp:
                link = Path(tmp) / name
                link.symlink_to(os.path.relpath(exe, target))
                link.replace(path)
    print(f"ACE_BIN_DIR={WORK / 'bin'}")


if __name__ == "__main__":
    main()
