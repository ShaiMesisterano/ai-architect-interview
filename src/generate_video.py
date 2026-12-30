"""Join each part's image and MP3 into one video, in the YAML order."""
import os

from moviepy.editor import AudioFileClip, ImageClip, concatenate_videoclips

from transcript import load_parts
from utils.logger import log_info


def generate_video(yaml_path, output_path):
    parts = load_parts(yaml_path)
    files = [(os.path.join(output_path, part.image), os.path.join(output_path, part.audio)) for part in parts]
    missing = [path for pair in files for path in pair if not os.path.exists(path)]
    if missing:
        raise FileNotFoundError(f"Missing files: {', '.join(missing)}")

    clips = []
    for image_path, audio_path in files:
        speech = AudioFileClip(audio_path)
        clips.append(ImageClip(image_path).set_duration(speech.duration).set_audio(speech))

    path = os.path.join(output_path, "video.mp4")
    video = concatenate_videoclips(clips)
    try:
        video.write_videofile(
            path, codec="libx264", audio_codec="aac", fps=24, logger=None,
            temp_audiofile=os.path.join(output_path, "video_audio.m4a"),
        )
    finally:
        for clip in clips:
            clip.audio.close()
    log_info(f"   {video.duration:.0f} seconds")
    return path
