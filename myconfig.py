from typing import cast, Type


def get(as_type: Type, key):
    from config import Config
    config = Config('config.cfg')
    return as_type(config[key])
