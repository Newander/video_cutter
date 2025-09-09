import logging

from db_funcs import prepare_database

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    # force=True
)

if __name__ == '__main__':
    prepare_database(from_scratch=False, no_print=False)
