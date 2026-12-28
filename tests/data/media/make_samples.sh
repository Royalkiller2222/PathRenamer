#!/bin/sh
# Rebuilds the tiny sample videos used by tests/test_mediainfo.py (one black
# frame and a little silence each, so they stay a few KB). Needs ffmpeg.
set -e
cd "$(dirname "$0")"
V="-f lavfi -i color=black:r=25"
A="-f lavfi -i anullsrc=sample_rate=48000"
mk() {  # mk <name> <size> <channel layout> <ffmpeg options...>
    name=$1; size=$2; layout=$3; shift 3
    ffmpeg -nostdin -loglevel error -y -f lavfi -i "color=black:s=$size:r=25" \
        -f lavfi -i "anullsrc=channel_layout=$layout:sample_rate=48000" \
        -frames:v 1 -t 0.04 -map_metadata -1 -fflags +bitexact "$@" "$name"
}
X264="-c:v libx264 -preset ultrafast -crf 51"
X265="-c:v libx265 -preset ultrafast -crf 51 -x265-params log-level=none"
mk h264_ac3_51.mkv        1920x800  5.1     $X264 -c:a ac3
mk hevc_eac3_51.mkv       3840x1600 5.1     $X265 -c:a eac3
mk h264_aac_71.mkv        1920x1080 7.1     $X264 -c:a aac
mk h264_dts_51.mkv        1280x720  5.1     $X264 -c:a dca -strict -2
mk av1_opus_20.mkv        1920x1080 stereo  -c:v libsvtav1 -preset 12 -svtav1-params log-level=0 -c:a libopus
mk vp9_vorbis_20.webm     1280x536  stereo  -c:v libvpx-vp9 -deadline realtime -c:a libvorbis
mk h264_truehd_51.mkv     1920x1080 5.1     $X264 -c:a truehd -strict -2
mk mpeg2_mp2_20.mkv       720x576   stereo  -c:v mpeg2video -c:a mp2
mk h264_flac_10.mkv       1440x1080 mono    $X264 -c:a flac
mk h264_aac_51.mp4        1920x1080 5.1     $X264 -c:a aac -movflags +faststart
mk hevc_ac3_51.mp4        3840x2160 5.1     $X265 -tag:v hvc1 -c:a ac3
mk h264_eac3_51.m4v       1280x720  5.1     $X264 -c:a eac3 -f mp4
mk h264_mp3_20.mov        852x480   stereo  $X264 -c:a libmp3lame
mk xvid_mp3_20.avi        720x480   stereo  -c:v libxvid -c:a libmp3lame
mk divx_ac3_51.avi        640x360   5.1     -c:v mpeg4 -vtag DX50 -c:a ac3

# One second of video with subtitles inside: English, and German ones that only translate signs
SRT=$(mktemp -d)
printf '1\n00:00:00,000 --> 00:00:01,000\nHello there\n' > "$SRT/en.srt"
printf '1\n00:00:00,000 --> 00:00:01,000\nBahnhof\n' > "$SRT/de.srt"
inside() {  # inside <name> <subtitle codec>
    ffmpeg -nostdin -loglevel error -y -f lavfi -i "color=black:s=64x36:r=5" \
        -f lavfi -i "anullsrc=channel_layout=mono:sample_rate=48000" -i "$SRT/en.srt" -i "$SRT/de.srt" \
        -map 0:v -map 1:a -map 2 -map 3 -t 1 -map_metadata -1 -fflags +bitexact $X264 -c:a aac -c:s "$2" \
        -metadata:s:s:0 language=eng -metadata:s:s:1 language=ger -metadata:s:s:1 title=Signs \
        -disposition:s:0 default -disposition:s:1 forced "$1"
}
inside subtitles_inside.mkv srt
inside subtitles_inside.mp4 mov_text

# Two chapters, whose names are a text track that isn't a subtitle; and the same with English subtitles
printf ';FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=500\ntitle=One\n' > "$SRT/chapters.txt"
printf '[CHAPTER]\nTIMEBASE=1/1000\nSTART=500\nEND=1000\ntitle=Two\n' >> "$SRT/chapters.txt"
chapters() {  # chapters <name> <what to put in besides the picture> ...
    out=$1; shift
    ffmpeg -nostdin -loglevel error -y -f lavfi -i "color=black:s=64x36:r=5" -i "$SRT/chapters.txt" -i "$SRT/en.srt" \
        -map 0:v "$@" -map_chapters 1 -t 1 -fflags +bitexact $X264 "$out"
}
chapters chapters.mp4
chapters chapters_and_subtitles.mp4 -map 2 -c:s mov_text -metadata:s:s:0 language=eng
rm -r "$SRT"
