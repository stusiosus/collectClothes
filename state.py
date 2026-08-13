"""Persistent 'already seen' storage and a single-instance guard.

The old seen_items.txt contained the same ID up to five times in a row - a
sign that IDs got appended without ever being deduplicated and that more than
one bot process was writing into the same file. Both is handled here.
"""

import logging
import os
import tempfile

logger = logging.getLogger("state")


def ensure_parent_dir(path):
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)


class SeenStore:
    def __init__(self, path, max_entries=5000):
        self.path = path
        self.max_entries = max_entries
        ensure_parent_dir(path)
        self._order = []
        self._ids = set()
        self._load()

    def _load(self):
        raw_lines = 0
        if os.path.exists(self.path):
            with open(self.path, "r") as handle:
                for line in handle:
                    item_id = line.strip()
                    if not item_id:
                        continue
                    raw_lines += 1
                    if item_id not in self._ids:
                        self._ids.add(item_id)
                        self._order.append(item_id)
        logger.info(f"Loaded {len(self._ids)} seen items ({raw_lines} lines in file)")
        if raw_lines != len(self._ids) or len(self._ids) > self.max_entries:
            self._compact()

    def __contains__(self, item_id):
        return str(item_id) in self._ids

    def __len__(self):
        return len(self._ids)

    def add(self, item_id):
        """Marks an item as seen. Returns False if it already was."""
        item_id = str(item_id)
        if item_id in self._ids:
            return False
        self._ids.add(item_id)
        self._order.append(item_id)
        if len(self._order) > self.max_entries * 1.1:
            self._compact()
        else:
            try:
                with open(self.path, "a") as handle:
                    handle.write(f"{item_id}\n")
            except OSError as err:
                logger.error(f"Could not persist seen item {item_id}: {err}")
        return True

    def _compact(self):
        """Rewrites the file deduplicated and pruned to the newest entries."""
        self._order = self._order[-self.max_entries:]
        self._ids = set(self._order)
        directory = os.path.dirname(os.path.abspath(self.path)) or "."
        try:
            fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".seen_", suffix=".tmp")
            with os.fdopen(fd, "w") as handle:
                handle.write("".join(f"{i}\n" for i in self._order))
            os.replace(tmp_path, self.path)
            logger.info(f"Compacted {self.path} to {len(self._order)} unique IDs")
        except OSError as err:
            # Bind-mounted single files cannot be replaced - fall back to truncating.
            logger.warning(f"Atomic compaction failed ({err}), rewriting in place")
            try:
                with open(self.path, "w") as handle:
                    handle.write("".join(f"{i}\n" for i in self._order))
            except OSError as write_err:
                logger.error(f"Could not rewrite {self.path}: {write_err}")


class PrimedSearches:
    """Remembers which searches already had their silent first round.

    Persisted, otherwise every restart would swallow the items that appeared
    while the bot was down.
    """

    def __init__(self, path="primed_searches.txt"):
        self.path = path
        ensure_parent_dir(path)
        self._names = set()
        if os.path.exists(path):
            try:
                with open(path) as handle:
                    self._names = {line.strip() for line in handle if line.strip()}
            except OSError as err:
                logger.warning(f"Could not read {path}: {err}")

    def __contains__(self, name):
        return name in self._names

    def add(self, name):
        if name in self._names:
            return
        self._names.add(name)
        try:
            with open(self.path, "a") as handle:
                handle.write(f"{name}\n")
        except OSError as err:
            logger.error(f"Could not persist primed search '{name}': {err}")


class InstanceLock:
    """Stops a second bot process from posting the same alerts twice.

    Uses flock, so the lock disappears by itself when the process dies - a
    leftover lock file can never block a restart.
    """

    def __init__(self, path="bot.lock"):
        self.path = path
        self._handle = None

    def acquire(self):
        import fcntl

        handle = open(self.path, "a+")
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.seek(0)
            owner = handle.read().strip() or "unknown"
            handle.close()
            raise RuntimeError(
                f"Another bot instance is already running (PID {owner}). "
                f"Stop it before starting a new one."
            )
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()))
        handle.flush()
        self._handle = handle

    def release(self):
        if self._handle is None:
            return
        try:
            self._handle.close()  # releases the flock
        except OSError:
            pass
        self._handle = None
