from dataclasses import dataclass

from .censor import Censor
from .config import Config
from .db import Db
from .mq import Mq
from .storage import Storage


@dataclass
class App:
    cfg: Config
    db: Db
    storage: Storage
    censor: Censor
    mq: Mq
