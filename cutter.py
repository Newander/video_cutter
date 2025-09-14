import logging
import shutil
import subprocess
from datetime import *
from pathlib import WindowsPath

from constant import CUT_DIR, NOTE_DIR, SRC_DIR
from db_model import CutFilm, DatabaseContextManager, VideoFile


# Preparing video fragments


class VideoCutter:
    def __init__(self, db_context: DatabaseContextManager | None = None, ):
        self.db_context = db_context or DatabaseContextManager()
        for srv_dir in (SRC_DIR, CUT_DIR):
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

    def handle(
            self,
            video: VideoFile,
            border: timedelta = timedelta(seconds=5)
    ):
        logging.info("Start handling")
        replacers = lambda s: (s.replace('(', '-')
                               .replace(')', '-')
                               .replace(':', '-'))
        video_file = WindowsPath(video.file_path)
        prepared_file = video_file
        if not video_file.exists():
            prepared_file = SRC_DIR / replacers(video_file.name)
        elif '(' in video_file.name:
            new_name = replacers(video_file.name)
            shutil.move(str(video_file), SRC_DIR / new_name)
            prepared_file = SRC_DIR / new_name
        if not prepared_file.exists():
            raise FileNotFoundError(f"File {prepared_file} not found")

        logging.info(f"Start cutting {prepared_file}")
        note_files = list(NOTE_DIR.glob(f"{video.id}_{video_file.stem}_*"))

        result_list = []
        for note_file in note_files:
            logging.info(f"Handling {note_file}")
            content = note_file.read_text().split('\n')[2:]
            for row in content:
                if not row:
                    continue
                handled_time = dict(part.split('=') for part in row.split())
                start_time = handled_time['start']

                start_ts = self.parse_video_time(start_time)
                if start_ts > border:
                    start_ts -= border
                else:
                    start_ts = timedelta(0)

                start_time = self.format_video_time(start_ts)
                end_time = str(handled_time.get('end', start_ts + timedelta(seconds=30)))
                end_ts = self.parse_video_time(end_time)
                end_time = self.format_video_time(end_ts + timedelta(seconds=5))
                tags = video.tags
                copy_file = CUT_DIR / '_'.join(video.tags) / replacers(
                    f'{tags[0]}_{tags[1]}_{prepared_file.stem}_{start_time}_{end_time}.mp4'
                )
                if not copy_file.parent.exists():
                    copy_file.parent.mkdir(parents=True)

                cmd = (f'ffmpeg -i "{prepared_file}" '
                       f'-ss {start_time} '
                       f'-to {end_time} '
                       f'-c copy "{copy_file}"')

                logging.warning(cmd)
                subprocess.run(cmd, shell=True)
                result_list.append(
                    dict(start_time=start_ts, end_time=end_ts, file_path=copy_file, file_name=copy_file.name)
                )

            note_file.unlink()
            logging.info(f"Finished {note_file}")

        logging.info("Finished handling")
        return result_list


def handle_cut():
    db_context = DatabaseContextManager()
    instance = VideoCutter()
    with db_context as session:
        for video in session.query(VideoFile).where(VideoFile.is_noted == True, VideoFile.is_processed == False).all():
            cut_films_descr = instance.handle(video)
            video.is_processed = True

            for descr in cut_films_descr:
                session.add(
                    CutFilm(
                        video_file=video,
                        start_time=(datetime.min + descr['start_time']).time(),
                        end_time=(datetime.min + descr['end_time']).time(),
                        file_path=str(descr['file_path']),
                        file_name=descr['file_name'],
                        file_size=descr['file_path'].stat().st_size
                    )
                )

            session.commit()


if __name__ == '__main__':
    handle_cut()
