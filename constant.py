from pathlib import WindowsPath

BASE_DIR = WindowsPath(__file__).parent
DB_NAME = 'video.db'

SRC_DIR = (BASE_DIR / 'src_dir').resolve().absolute()
CUT_DIR = (BASE_DIR / 'cut_dir').resolve().absolute()
NOTE_DIR = (BASE_DIR / 'notes').resolve().absolute()
