ffmpeg -f v4l2 -framerate 30 -video_size 1920x1080 -i /dev/video2 -vsync 0 -t 10 -c:v libx264 -preset fast output.mp4
