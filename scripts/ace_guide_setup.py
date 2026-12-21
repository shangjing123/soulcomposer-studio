"""Build an isolated ACE-Step synth with opt-in paired pitch conditioning.

Run after preparing the standard ACE-Step source and toolchain. This leaves
the standard executables and the fast binary links untouched. For a single
cover with audio_codes, pass --src-audio <paired WAV> and set SC_GUIDE_MIX,
SC_GUIDE_PAIR=1 and SC_GUIDE_STEPS on the synth subprocess only.
"""
import argparse
import os
import platform
import shutil
import subprocess

if __package__:
    from .ace_fast_setup import ACE, REVISION, patch
else:
    from ace_fast_setup import ACE, REVISION, patch

WORK = ACE / "hybrid"
OPS = "src/pipeline-synth-ops.cpp"
ROUTE = r"""
// Hybrid guide is explicit and only overrides a single paired cover job.
// Source-derived 25 Hz latents carry melody. LM-derived latents carry the song.
// Never interpolate the discrete 5 Hz code IDs, or modify the conditioning mask.
static bool sc_hybrid(const SynthState & s) {
    return std::getenv("SC_GUIDE_MIX") && s.use_source_context && s.have_cover && s.have_codes &&
           s.per_codes.size()==1 && s.rr.cover_noise_strength==0.0f && s.rr.audio_cover_strength==1.0f &&
           (s.rr.task_type == TASK_COVER || s.rr.task_type == TASK_COVER_NOFSQ);
}
"""
MIX = r"""
    if (sc_hybrid(s)) {
        const char * guide = std::getenv("SC_GUIDE_MIX");
        const char * steps = std::getenv("SC_GUIDE_STEPS");
        const char * pair = std::getenv("SC_GUIDE_PAIR");
        float weight = std::strtof(guide, nullptr);
        if (!std::isfinite(weight) || weight<0.f || weight>.8f) weight=0.f;
        // Optionally subtract a same-timbre, flat-pitch carrier. The stem then
        // contributes only the motion relative to its own repeated pitch.
        int half = pair && std::atoi(pair) ? s.T_cover/2 : 0;
        int n = std::min(s.T, half ? half : s.T_cover);
        if (steps) {
            int cut = std::atoi(steps);
            if (cut>0 && cut<s.num_steps) {
                s.context_silence = s.context;     // switch back to LM-only
                s.cover_steps = cut;
            }
        }
        for (int t=0; t<n; ++t) {
            // Smooth 80ms lead-in and 520ms return to the LM-only signal.
            const float env = std::min({1.f, (t+1)/2.f, (n-t)/13.f});
            const float w = weight * env;
            for (int c=0; c<s.Oc; ++c) {
                float & x = s.context[t*s.ctx_ch+c];
                const float guide_val = s.cover_latents[t*s.Oc+c];
                const float baseline = half ? s.cover_latents[(t+half)*s.Oc+c] : x;
                x += w * (guide_val-baseline);
            }
        }
        std::fprintf(stderr, "[Hybrid] mix=%.3f guide-frames=%d LM-frames=%d steps=%d residual=%d\n",
                     weight,n,s.T,s.cover_steps,half!=0);
        return;
    }"""


def guide_source(code: str) -> str:
    """In paired mode keep the LM length and context, then add the guide delta."""
    header = "#include <charconv>"
    resolve = "int ops_resolve_T(const AceSynth * ctx, SynthState & s) {"
    cover = "    if (s.use_source_context && s.have_cover) {\n        "
    ordinary = "    if (s.use_source_context && s.have_cover && !sc_hybrid(s)) {\n        "
    anchor = "    s.cover_steps = -1;"
    for before, after in (
        (header, header + "\n#include <algorithm>\n#include <cmath>"),
        (resolve, ROUTE + resolve),
        (cover + "s.T", ordinary + "s.T"),
        (cover + "// Cover/Lego", ordinary + "// Cover/Lego"),
        (anchor, anchor + MIX),
    ):
        if code.count(before) != 1:
            raise RuntimeError(f"Unexpected ACE-Step source around {before!r}")
        code = code.replace(before, after)
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="Check the existing build without modifying it")
    group.add_argument("--rebuild", action="store_true", help="Reapply the patch and run CMake")
    args = parser.parse_args()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise SystemExit("This build requires Apple Silicon.")
    original = ACE / "source"
    if not (original / OPS).is_file():
        raise SystemExit("Prepare the ordinary ACE-Step source first.")
    if subprocess.check_output(["git", "-C", original, "rev-parse", "HEAD"], text=True).strip() != REVISION:
        raise SystemExit("Unexpected acestep.cpp revision.")
    src = WORK / "src"
    build = WORK / "build"
    synth = build / "ace-synth"
    target = src / OPS
    code = guide_source((original / OPS).read_text())

    def current():
        return (target.is_file() and target.read_text() == code and os.access(synth, os.X_OK)
                and b"[Hybrid] mix=" in synth.read_bytes())

    if args.rebuild or not current():
        if args.check:
            raise SystemExit("Missing or stale paired guide synth.")
        shutil.copytree(original, src, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git"))
        patch(src)
        target.write_text(code)
        env = dict(os.environ, PATH=str(ACE / "build-env" / "bin") + os.pathsep + os.environ["PATH"])
        subprocess.run(["cmake", "-S", src, "-B", build, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                        "-DGGML_METAL=ON", "-DGGML_METAL_EMBED_LIBRARY=ON", "-DBUILD_SHARED_LIBS=OFF"],
                       check=True, env=env)
        subprocess.run(["cmake", "--build", build, "--target", "ace-synth", "-j3"], check=True, env=env)
        if not current():
            raise SystemExit("Guide build verification failed.")
    print(synth)


if __name__ == "__main__":
    main()
