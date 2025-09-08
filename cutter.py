import logging
import shutil
import subprocess
from datetime import *

from sqlalchemy.orm import Session

from constant import BASE_DIR


# Preparing video fragments


class VideoCutter:
    src_dir = (BASE_DIR / 'src_dir').resolve().absolute()
    cut_dir = (BASE_DIR / 'cut_dir').resolve().absolute()

    def __init__(self):
        for srv_dir in (self.src_dir, self.cut_dir):
            if not srv_dir.exists():
                srv_dir.mkdir()

    @staticmethod
    def parse_video_time(time_in: str) -> timedelta:
        hours, minutes, seconds = map(int, time_in.split(":"))
        return timedelta(hours=hours, minutes=minutes, seconds=seconds)

    @staticmethod
    def format_video_time(td: timedelta) -> str:
        total_seconds = int(td.total_seconds())
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02}:{minutes:02}:{seconds:02}"

    def handle(self):
        border = timedelta(seconds=5)
        replacers = lambda s: (s.replace('(', '-')
                               .replace(')', '-')
                               .replace(':', '-'))
        result_list = []
        for handle_file_name, start_time, end_time in (
                ('GX011771.MP4', '00:00:00', '00:00:12'),
        ):
            handle_file = self.src_dir / handle_file_name
            if not handle_file.exists():
                handle_file = self.src_dir / replacers(handle_file.name)
            elif '(' in handle_file.name:
                new_name = replacers(handle_file.name)
                shutil.move(str(handle_file), self.src_dir / new_name)
                handle_file = self.src_dir / new_name

            start_ts = self.parse_video_time(start_time)
            if start_ts > border:
                start_ts -= border
            else:
                start_ts = timedelta(0)

            start_time = self.format_video_time(start_ts)
            end_time = self.format_video_time(self.parse_video_time(end_time) + timedelta(seconds=5))
            copy_file = self.cut_dir / replacers(
                f'{handle_file.parent.name}_{handle_file.stem}_{start_time}_{end_time}.mp4')
            cmd = (f'ffmpeg -i "{handle_file}" '
                   f'-ss {start_time} '
                   f'-to {end_time} '
                   f'-c copy "{copy_file}"')

            logging.warning(cmd)
            result = subprocess.run(cmd, shell=True)
            result_list.append(result)

        return result_list


if __name__ == '__main__':
    instance = VideoCutter()
    instance.handle()
