"""Sealed bundles: private data as `age` ciphertext in normal Git.

Per house, `sealed/` holds up to two bundles, each `<name>.age` (the ciphertext) beside `<name>.recipients` (the public
keys it is sealed to, one per key, each under a `# <owner> <kind>` comment). `human` is for the owners; `agent` is the
only one an agent session may unlock. The plain working copy lives in `unlocked/<name>/` (git-ignored, denied by
policy.toml). No custom crypto: this wraps the `age` CLI and age-plugin-yubikey, and unpacks only plain, once-named,
size-capped files from a decrypted tar."""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

BUNDLES = ("human", "agent")
KINDS = ("primary", "spare", "recovery", "agent")
MAGIC = b"age-encryption.org/v1"
RECIPIENT = re.compile(r"age1[a-z0-9]{20,}")  # age1... and age1yubikey1...; the bech32 charset is lowercase and digits
STANZA = re.compile(rb"^-> (\S+)", re.M)
MAX_FILE_MIB = 5
MAX_FILES = 2000
AGENT_PROCESSES = ("claude", "codex", "agy", "gemini")


class SealError(Exception):
    """Anything that stops a seal operation; the message says what to do."""


def config_dir():
    return Path(os.environ.get("HOUSE_CONFIG", Path.home() / ".config" / "house"))


def sidecar(house, name):
    """Tracked file: `<sha256 of the recipients file> <sha256 of the ciphertext>` as sealed together."""
    return paths(house, name)[0].with_suffix(".sealed-to")


def paths(house, name):
    """(ciphertext, recipients file, working directory, stamp file) of a bundle of this house folder."""
    house = Path(house)
    sealed = house / "sealed"
    return sealed / f"{name}.age", sealed / f"{name}.recipients", house / "unlocked" / name, house / "unlocked" / f".{name}.sha256"


def parse_recipients(text):
    """[(owner, kind, key)] from a recipients file. Every key line needs a `# <owner> <kind>` comment just above it."""
    out, label = [], None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            label = line[1:].split()
            continue
        if not RECIPIENT.fullmatch(line):
            raise SealError(f"recipients line {n} is not an age public key")
        if not label or len(label) != 2 or label[1] not in KINDS:
            raise SealError(f"recipients line {n}: put `# <owner> <{'|'.join(KINDS)}>` on the line above the key")
        out.append((label[0].lower(), label[1], line))
        label = None
    return out


def check_recipients(name, entries, owners):
    """Problems with a bundle's recipients (the rules of docs/foundation.md): the human bundle names a primary for every
    owner and one offline recovery key; the agent bundle has an agent key (and may list the owners' keys) and never the
    recovery key."""
    problems = []
    keys = [k for _, _, k in entries]
    if len(set(keys)) != len(keys):
        problems.append(f"{name}: a recipient is listed twice")
    kinds = [kind for _, kind, _ in entries]
    if name == "human":
        for owner in owners:
            if not any(o == owner and kind == "primary" for o, kind, _ in entries):
                problems.append(f"human: no primary key for {owner}")
        if kinds.count("recovery") != 1:
            problems.append("human: exactly one recovery key is required")
        problems += [f"human: unknown owner {o}" for o in sorted({o for o, kind, _ in entries if kind != "recovery"} - set(owners))]
        problems += ["human: an agent key must not read it" for kind in kinds if kind == "agent"]
    elif name == "agent":
        problems += ["agent: the recovery key must not read it" for kind in kinds if kind == "recovery"]
        if "agent" not in kinds:
            problems.append("agent: no agent key")
    return problems


def stanza_count(ciphertext):
    head = ciphertext.split(b"\n--- ", 1)[0]
    return len([t for t in STANZA.findall(head) if not t.endswith(b"-grease")])


def check_bundle(house, name, owners):
    """Problems for one bundle of one house (empty when the bundle is not set up yet)."""
    age, rec, _, _ = paths(house, name)
    if not age.exists() and not rec.exists():
        return []
    where = f"{Path(house).name}/{name}"
    try:
        entries = parse_recipients(rec.read_text()) if rec.exists() else []
    except SealError as e:
        return [f"{where}: {e}"]
    problems = [f"{where}: {p}" for p in check_recipients(name, entries, owners)]
    if age.exists():
        data = age.read_bytes()
        if not data.startswith(MAGIC):
            problems.append(f"{where}: {age.name} is not an age file")
        elif not sidecar_current(house, name):
            problems.append(f"{where}: {age.name} is not the file sealed to the current recipients (re-seal: make seal)")
        elif stanza_count(data) != len(entries):
            problems.append(f"{where}: {age.name} is sealed to {stanza_count(data)} keys but recipients lists {len(entries)}"
                            " (re-seal: make seal)")
    elif entries:
        problems.append(f"{where}: recipients without {age.name}")
    return problems


# --- packing -------------------------------------------------------------------------------------------------------

def pack(files):
    """{relative path: bytes} as one tar, the same bytes for the same content (sorted, no times, owners or modes)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for rel, content in sorted(files.items()):
            info = tarfile.TarInfo(rel)
            info.size, info.mode = len(content), 0o600
            tar.addfile(info, io.BytesIO(content))
    return buf.getvalue()


def safe_name(name):
    parts = name.split("/")
    return bool(name) and not name.startswith("/") and all(p not in ("", ".", "..") for p in parts) and "\0" not in name


def unpack(blob):
    """{path: bytes} from a tar; anything but a plain, once-named, size-capped file with a safe relative name is refused
    (anyone can encrypt to a public recipient, so a decrypted bundle is not trusted)."""
    files = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:") as tar:
            for info in tar:
                if not info.isreg() or not safe_name(info.name) or info.name in files:
                    raise SealError(f"the bundle holds something not allowed: {info.name!r}")
                if info.size > MAX_FILE_MIB * 2**20 or len(files) >= MAX_FILES:
                    raise SealError("the bundle holds a file that is too large or too many files")
                files[info.name] = tar.extractfile(info).read()
    except tarfile.TarError as e:
        raise SealError(f"the bundle is not a tar: {e}") from e
    return files


def digest(files):
    h = hashlib.sha256()
    for rel, content in sorted(files.items()):
        h.update(f"{rel}\0{len(content)}\0".encode() + content)
    return h.hexdigest()


def read_tree(directory):
    """The plain files of a working copy ({path: bytes}), under the limits unpack enforces. .DS_Store is skipped."""
    files = {}
    for p in sorted(Path(directory).rglob("*")):
        if p.is_symlink():
            raise SealError(f"{p} is a symbolic link; the bundle holds plain files only")
        if p.is_file() and p.name != ".DS_Store":
            rel = p.relative_to(directory).as_posix()
            if not safe_name(rel) or p.stat().st_size > MAX_FILE_MIB * 2**20 or len(files) >= MAX_FILES:
                raise SealError(f"{rel}: not allowed in a bundle (name, over {MAX_FILE_MIB} MiB, or more than {MAX_FILES} files)")
            files[rel] = p.read_bytes()
    return files


def write_tree(directory, files):
    directory = Path(directory)
    if directory.exists():
        shutil.rmtree(directory)
    directory.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(directory.parent, 0o700)
    try:
        directory.mkdir(mode=0o700)
        for rel, content in files.items():
            target = directory / rel
            for parent in reversed([q for q in target.parents if directory in q.parents or q == directory]):
                parent.mkdir(exist_ok=True, mode=0o700)
                os.chmod(parent, 0o700)
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(content)
    except OSError as e:
        shutil.rmtree(directory, ignore_errors=True)
        raise SealError(f"could not write the working copy (names that clash on this disk?): {e}") from e


# --- age -----------------------------------------------------------------------------------------------------------

def age(args, data=None, interactive=False):
    """Run age. interactive: its messages (a YubiKey asking for a PIN or a touch) reach the terminal."""
    try:
        done = subprocess.run(["age", *args], input=data, stdout=subprocess.PIPE,
                              stderr=None if interactive else subprocess.PIPE, timeout=120)
    except FileNotFoundError as e:
        raise SealError("age is not installed (brew install age)") from e
    except subprocess.TimeoutExpired as e:
        raise SealError("age timed out (a YubiKey waiting for a touch or a PIN?)") from e
    if done.returncode:
        raise SealError("age failed: " + (done.stderr or b"see the message above").decode(errors="replace").strip()[:300])
    return done.stdout


def agents_running():
    """Names of agent programs running now (accident prevention for unlock, not isolation)."""
    out = subprocess.run(["ps", "-axo", "comm="], capture_output=True, text=True).stdout.splitlines()
    return sorted({os.path.basename(c.strip()) for c in out} & set(AGENT_PROCESSES))


# --- approval (per computer) ----------------------------------------------------------------------------------------

def _approved_file():
    return config_dir() / "approved.json"


def recipients_hash(rec):
    return hashlib.sha256(Path(rec).read_bytes()).hexdigest()


def sealed_pair(house, name):
    """What the sidecar says the ciphertext and recipients were sealed as: `<recipients sha> <ciphertext sha>`."""
    age_path, rec, _, _ = paths(house, name)
    return f"{recipients_hash(rec)} {file_sha(age_path)}"


def sidecar_current(house, name):
    side = sidecar(house, name)
    return side.exists() and side.read_text().strip() == sealed_pair(house, name)


def approve(house, name, owners):
    """Record this computer's approval of the recipients now in the file. The caller shows the keys first."""
    age_path, rec, _, _ = paths(house, name)
    problems = check_recipients(name, parse_recipients(rec.read_text()), owners)
    if problems:
        raise SealError("; ".join(problems))
    f = _approved_file()
    data = _approved_data()
    data[f"{Path(house).resolve()}/{name}"] = recipients_hash(rec)
    f.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True))
    os.replace(tmp, f)
    return data


def _approved_data():
    f = _approved_file()
    try:
        return json.loads(f.read_text()) if f.exists() else {}
    except ValueError as e:
        raise SealError(f"{f} is damaged; delete it and approve again") from e


def approved(house, name):
    _, rec, _, _ = paths(house, name)
    data = _approved_data()
    return data.get(f"{Path(house).resolve()}/{name}") == recipients_hash(rec)


# --- operations ----------------------------------------------------------------------------------------------------

def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest() if Path(path).exists() else ""


def write_stamp(stamp, files, age_path, cipher_sha=None):
    """The stamp says which plain content and which ciphertext the working copy was last in step with."""
    stamp.write_text(f"{digest(files)}:{cipher_sha or file_sha(age_path)}")
    os.chmod(stamp, 0o600)


def in_step(stamp, files, age_path):
    return stamp.exists() and stamp.read_text().strip() == f"{digest(files)}:{file_sha(age_path)}"


def refuse_symlinks(house, plain):
    if (Path(house) / "unlocked").is_symlink() or plain.is_symlink():
        raise SealError("unlocked/ must be a real folder, not a link")


def seal(house, name, owners, force=False):
    """Seal unlocked/<name>/ to the bundle's recipients. Needs no secret. Returns True when the ciphertext was written.
    It is rewritten when the content changed, when the recipients differ from those the ciphertext was sealed to (a key
    added or removed), or when the ciphertext on disk is not the one the working copy came from."""
    age_path, rec, plain, stamp = paths(house, name)
    refuse_symlinks(house, plain)
    if not plain.is_dir():
        raise SealError(f"nothing to seal: {plain} does not exist (unlock first, or create the folder)")
    if not rec.exists():
        raise SealError(f"no {rec.name}: add recipients first (make add-yubikey)")
    problems = check_recipients(name, parse_recipients(rec.read_text()), owners)
    if problems:
        raise SealError("; ".join(problems))
    if not approved(house, name):
        raise SealError(f"{rec.name} was not approved on this computer: check its keys with the other owner, then make approve")
    files = read_tree(plain)
    side = sidecar(house, name)
    if age_path.exists() and not force and not (stamp.exists() and stamp.read_text().strip().endswith(":" + file_sha(age_path))):
        raise SealError(
            f"{age_path.name} changed since you unlocked (a pull or a checkout?): sealing now would drop what it "
            "gained. Copy your edits out, make lock DISCARD=1, unlock again, re-apply them, then seal (FORCE=1 overrides)"
        )
    if age_path.exists() and sidecar_current(house, name) and in_step(stamp, files, age_path):
        return False
    cipher = age(["-R", str(rec)], pack(files))
    age_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = age_path.with_name(age_path.name + ".tmp")
    tmp.write_bytes(cipher)
    os.replace(tmp, age_path)
    side.write_text(sealed_pair(house, name) + "\n")
    write_stamp(stamp, files, age_path)
    return True


def unlock(house, name, identity, owners):
    """Decrypt the bundle into unlocked/<name>/ with an identity file (a plain age identity, or one printed by
    `age-plugin-yubikey --identity`). The human bundle is refused while an agent program runs."""
    age_path, rec, plain, stamp = paths(house, name)
    refuse_symlinks(house, plain)
    if not age_path.exists():
        raise SealError(f"{age_path.name} does not exist")
    if name == "human" and agents_running():
        raise SealError(f"human data stays locked while agent programs run ({', '.join(agents_running())}); stop them first")
    if not approved(house, name):
        raise SealError(f"{rec.name} changed or was never approved on this computer: verify its keys, then make approve")
    if plain.exists():
        raise SealError(f"{plain} is already unlocked (make lock first)")
    if not Path(identity).is_file():
        raise SealError(f"no identity file at {identity}")
    cipher = age_path.read_bytes()  # read once: what is decrypted is what the stamp binds
    files = unpack(age(["-d", "-i", str(identity)], cipher, interactive=True))
    write_tree(plain, files)
    write_stamp(stamp, files, age_path, hashlib.sha256(cipher).hexdigest())
    return sorted(files)


def lock(house, name, discard=False):
    """Remove the plain working copy. Refuses when it differs from what was sealed, or when the ciphertext on disk is no
    longer the one it came from (a checkout or a pull replaced it), unless discard."""
    age_path, rec, plain, stamp = paths(house, name)
    refuse_symlinks(house, plain)
    if not plain.exists():
        return False
    if not discard and not in_step(stamp, read_tree(plain), age_path):
        raise SealError(f"{plain.name} has changes that are not sealed (make seal), or discard them: make lock DISCARD=1")
    shutil.rmtree(plain)
    stamp.unlink(missing_ok=True)
    return True


BACKUP_SUFFIXES = (".age", ".recipients", ".sealed-to")


def backup(root, dest):
    """Copy every house's ciphertext and recipients to a folder outside the repository, with a sha256 list, and check it."""
    root, dest = Path(root).resolve(), Path(dest).resolve()
    if dest == root or root in dest.parents:
        raise SealError("the backup folder must be outside the repository")
    dest.mkdir(parents=True, exist_ok=True)
    sums = []
    for src in sorted((root / "houses").glob("*/sealed/*")):
        if src.suffix not in BACKUP_SUFFIXES:
            continue
        rel = src.relative_to(root).as_posix()
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
        sums.append(f"{file_sha(target)}  {rel}")
    if not sums:
        raise SealError("nothing to back up: no sealed files yet")
    (dest / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    return verify_backup(dest)


def verify_backup(dest):
    """Check every file of a backup against its SHA256SUMS; returns the number of files."""
    dest = Path(dest).resolve()
    try:
        lines = [ln for ln in (dest / "SHA256SUMS").read_text().splitlines() if ln]
    except OSError as e:
        raise SealError(f"no SHA256SUMS in {dest}") from e
    if not lines:
        raise SealError("the backup lists no files")
    for ln in lines:
        m = re.fullmatch(r"([0-9a-f]{64})  (houses/[a-z][a-z0-9-]*/sealed/[A-Za-z0-9._-]+)", ln)
        if not m or not m.group(2).endswith(BACKUP_SUFFIXES):
            raise SealError(f"malformed or unexpected line in SHA256SUMS: {ln[:80]!r}")
        if file_sha(dest / m.group(2)) != m.group(1):
            raise SealError(f"backup file differs or is missing: {m.group(2)}")
    return len(lines)


def new_yubikey(name, serial=None):
    """Run age-plugin-yubikey --generate (PIN once, touch always) and return the new public recipient. Interactive."""
    cmd = ["age-plugin-yubikey", "--generate", "--pin-policy", "once", "--touch-policy", "always", "--name", name]
    if serial:
        cmd += ["--serial", serial]
    done = subprocess.run(cmd, stdout=subprocess.PIPE, text=True)
    if done.returncode:
        raise SealError("age-plugin-yubikey failed (key plugged in? slot free?)")
    found = RECIPIENT.findall(done.stdout)
    if len(found) != 1:
        raise SealError("could not find the new recipient in the plugin's output")
    return found[0]


def add_recipient(house, names, owner, kind, key):
    """Append a labelled recipient to each named bundle's recipients file. The bundle must then be re-sealed and approved."""
    if kind not in KINDS or not re.fullmatch(r"[a-z]+", owner):
        raise SealError("owner is lowercase letters; kind is " + "|".join(KINDS))
    if not RECIPIENT.fullmatch(key):
        raise SealError("not an age public key")
    for name in names:
        _, rec, _, _ = paths(house, name)
        rec.parent.mkdir(parents=True, exist_ok=True)
        text = rec.read_text() if rec.exists() else ""
        if key in text.split():
            raise SealError(f"{key[:14]}... is already a recipient of {name}")
        rec.write_text(text + ("" if text.endswith("\n") or not text else "\n") + f"# {owner} {kind}\n{key}\n")
