import logging
import os
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class CommandResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


def data_home(home=None):
    base = Path(home) if home else Path.home()
    return base / ".local" / "share" / "ffmax-droid"


def package_dir():
    return Path(__file__).resolve().parent


def data_path(name):
    return package_dir() / "data" / name


def setup_logger(verbose=False, log_path=None, dry_run=False):
    logger = logging.getLogger("ffmax_droid")
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.handlers.clear()
    logger.propagate = False
    formatter = logging.Formatter("%(levelname)s: %(message)s")
    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(formatter)
    logger.addHandler(stream)
    if log_path and not dry_run:
        log_path = Path(log_path)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    return logger


def default_log_path(home=None):
    return data_home(home) / "setup.log"


def format_command(command):
    return shlex.join(str(part) for part in command)


class Runner:
    def __init__(self, dry_run=False, logger=None):
        self.dry_run = dry_run
        self.logger = logger or logging.getLogger("ffmax_droid")

    def _log_command(self, command, cwd=None):
        text = format_command(command)
        if cwd:
            text = f"(cd {cwd} && {text})"
        if self.dry_run:
            self.logger.info("[dry-run] %s", text)
            print(f"[dry-run] {text}", file=sys.stderr)
        else:
            self.logger.debug("run: %s", text)

    def run(self, command, cwd=None, env=None, input_text=None, check=False):
        command = [str(part) for part in command]
        self._log_command(command, cwd=cwd)
        if self.dry_run:
            return CommandResult(0, "", "")
        merged_env = None
        if env is not None:
            merged_env = dict(os.environ)
            merged_env.update(env)
        completed = subprocess.run(
            command, cwd=str(cwd) if cwd else None, env=merged_env,
            input=input_text, capture_output=True, text=True)
        result = CommandResult(completed.returncode, completed.stdout or "", completed.stderr or "")
        if completed.stdout and self.logger.isEnabledFor(logging.DEBUG):
            self.logger.debug(completed.stdout.rstrip())
        if check and result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip()
            raise RuntimeError(f"command failed ({result.returncode}): {format_command(command)}\n{detail}")
        return result

    def popen(self, command, cwd=None, env=None):
        command = [str(part) for part in command]
        self._log_command(command, cwd=cwd)
        if self.dry_run:
            return None
        merged_env = None
        if env is not None:
            merged_env = dict(os.environ)
            merged_env.update(env)
        return subprocess.Popen(command, cwd=str(cwd) if cwd else None, env=merged_env)


def find_root_prefix(which=shutil.which):
    for name in ("sudo", "doas", "pkexec"):
        found = which(name)
        if found:
            return [found]
    return None


class RootRunner(Runner):
    def __init__(self, dry_run=False, logger=None, prefix=None):
        super().__init__(dry_run=dry_run, logger=logger)
        if prefix is not None:
            self.prefix = list(prefix)
        elif dry_run:
            self.prefix = find_root_prefix() or ["sudo"]
        else:
            found = find_root_prefix()
            if not found:
                raise RuntimeError("no privilege escalation tool found (need sudo, doas, or pkexec in PATH)")
            self.prefix = found

    def run(self, command, cwd=None, env=None, input_text=None, check=False):
        full = list(self.prefix)
        if env:
            env_args = [f"{key}={value}" for key, value in env.items()]
            full += ["env"] + env_args
        full += [str(part) for part in command]
        return super().run(full, cwd=cwd, input_text=input_text, check=check)

    def popen(self, command, cwd=None, env=None):
        full = list(self.prefix)
        if env:
            full += ["env"] + [f"{key}={value}" for key, value in env.items()]
        full += [str(part) for part in command]
        return super().popen(full, cwd=cwd)
