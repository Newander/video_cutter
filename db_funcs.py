from pathlib import WindowsPath

from sqlalchemy.orm import Session

from constant import SRC_DIR
from cutter import VideoCutter
from db_model import CutFilm, DatabaseContextManager, VideoFile


def prepare_database(
        db_context: DatabaseContextManager | None = None,
        *,
        from_scratch: bool = False,
        no_print: bool = False
) -> None:
    """Пример использования"""
    # Инициализируем базу данных
    db_context = db_context or DatabaseContextManager()
    db_context.init_database(drop_before=from_scratch)

    with db_context as session:
        if from_scratch:
            VideoFile.clean(session)
            CutFilm.clean(session)
            sync_file_to_db(SRC_DIR, session)
        else:
            videos = VideoFile.get_all(session)
            sync_file_to_db(
                SRC_DIR,
                session,
                existed_files=[WindowsPath(v.file_path) for v in videos]
            )

    if no_print:
        return

    with db_context as session:
        videos = VideoFile.get_all(session)
        print('VideoFiles listing')
        for video in videos:
            print(f"Файл: {video.filename}, Размер: {video.fmt_file_size('GB')}, Тэги: {video.tags}")


def sync_file_to_db(
        src_dir: WindowsPath,
        session: Session,
        existed_files: list[WindowsPath] | None = None,
        tags: list | None = None
) -> None:
    """ Adding all files to database from the given directory """
    dirs_to_iter = []
    tags = (tags or []).copy()
    existed_files = existed_files or []

    if src_dir.name != SRC_DIR.name:
        tags.append(src_dir.name)

    for file_or_dir in src_dir.iterdir():
        if file_or_dir.is_file() and file_or_dir.suffix.lower() == '.mp4' and file_or_dir not in existed_files:
            VideoFile.add(
                session,
                filename=file_or_dir.name,
                file_path=file_or_dir,
                file_size=file_or_dir.stat().st_size,
                tags=tags,
            )
        elif file_or_dir.is_dir():
            dirs_to_iter.append(file_or_dir)

    for dir_ in dirs_to_iter:
        sync_file_to_db(dir_, session, existed_files, tags)
