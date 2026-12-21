"""Generate the README animation from the checked comparison video."""

from pathlib import Path
import subprocess
import imageio_ffmpeg

media = Path(__file__).resolve().parents[1] / "media"
# Keep the synchronized boards, labels and counters. The README supplies the caption.
filters = (
    "crop=1520:542:40:228,fps=10,scale=912:-1:flags=lanczos,split[a][b];"
    "[a]palettegen=max_colors=112:stats_mode=diff[p];"
    "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
)
if __name__ == "__main__":
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-v",
            "error",
            "-y",
            "-i",
            str(media / "03-comparison.mp4"),
            "-filter_complex",
            filters,
            "-loop",
            "0",
            str(media / "comparison.gif"),
        ],
        check=True,
    )
