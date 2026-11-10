"""Local accounts for the classroom LAN: admin, per-room controllers and viewers.

Accounts live in USERS_FILE (gitignored) with PBKDF2 password hashes. Manage them with:
    python -m backend.auth add <username> admin
    python -m backend.auth add <username> controller room1[,room2]
    python -m backend.auth add <username> viewer
    python -m backend.auth remove <username>
    python -m backend.auth list
"""
import base64
import binascii
import getpass
import hashlib
import hmac
import json
import re
import secrets
import sys
import time
from . import config

ROLES = ("admin", "controller", "viewer")
COOKIE = "ttl_session"
ITERATIONS = 200_000
# Without SESSION_SECRET every restart signs out all users, which is safe but inconvenient.
_secret = config.SESSION_SECRET.encode() or secrets.token_bytes(32)
_DUMMY_HASH = None


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), ITERATIONS).hex()
    return "pbkdf2_sha256$%d$%s$%s" % (ITERATIONS, salt, digest)


def verify_password(password, stored):
    try:
        _, iterations, salt, digest = stored.split("$")
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations)).hex()
    except (AttributeError, ValueError):
        return False
    return hmac.compare_digest(candidate, digest)


def load_users():
    try:
        return json.loads(config.USERS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def save_users(users):
    config.USERS_FILE.write_text(json.dumps(users, indent=2, ensure_ascii=False), encoding="utf-8")


def public(username, user):
    return {"username": username, "role": user["role"], "rooms": user.get("rooms", [])}


def authenticate(username, password):
    global _DUMMY_HASH
    user = load_users().get(username)
    # Hash even for unknown names so the response time does not reveal which accounts exist.
    _DUMMY_HASH = _DUMMY_HASH or hash_password(secrets.token_hex(8))
    ok = verify_password(password, user["password"] if user else _DUMMY_HASH)
    return public(username, user) if ok and user else None


def issue(username):
    expires = int(time.time()) + config.SESSION_HOURS * 3600
    body = "%s|%d" % (username, expires)
    signature = hmac.new(_secret, body.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(("%s|%s" % (body, signature)).encode()).decode()


def session_user(token):
    """The user behind a session cookie, re-read from USERS_FILE so removals and role changes apply at once."""
    if not config.AUTH_ENABLED:
        return {"username": "local", "role": "admin", "rooms": ["*"]}
    try:
        username, expires, signature = base64.urlsafe_b64decode((token or "").encode()).decode().rsplit("|", 2)
        expires = int(expires)
    except (ValueError, UnicodeDecodeError, binascii.Error):
        return None
    expected = hmac.new(_secret, ("%s|%d" % (username, expires)).encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected) or expires < time.time():
        return None
    user = load_users().get(username)
    return public(username, user) if user else None


def can_control(user, room_id):
    """Admin controls every room, a controller only the rooms listed for it, a viewer none."""
    rooms = user.get("rooms") or []
    return user["role"] == "admin" or (user["role"] == "controller" and ("*" in rooms or room_id in rooms))


def main(argv):
    users = load_users()
    if len(argv) in (3, 4) and argv[0] == "add":
        username, role = argv[1], argv[2]
        rooms = [room for room in argv[3].split(",") if room] if len(argv) == 4 else []
        known = {room["id"] for room in config.ROOMS} | {"*"}
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", username) or role not in ROLES or not set(rooms) <= known:
            sys.exit("Tên 1–32 ký tự (chữ, số, _ . -), vai trò admin/controller/viewer, phòng thuộc %s" % sorted(known))
        if role == "controller" and not rooms:
            sys.exit("Tài khoản controller cần danh sách phòng, ví dụ room1 hoặc room1,room2")
        password = getpass.getpass("Mật khẩu cho %s: " % username)
        if len(password) < 8 or password != getpass.getpass("Nhập lại mật khẩu: "):
            sys.exit("Mật khẩu cần ít nhất 8 ký tự và hai lần nhập phải giống nhau")
        users[username] = {"role": role, "rooms": rooms, "password": hash_password(password)}
        save_users(users)
        print("Đã lưu tài khoản %s (%s) vào %s" % (username, role, config.USERS_FILE))
    elif len(argv) == 2 and argv[0] == "remove":
        if users.pop(argv[1], None) is None:
            sys.exit("Không có tài khoản %s" % argv[1])
        save_users(users)
        print("Đã xóa tài khoản %s" % argv[1])
    elif argv == ["list"]:
        for username, user in sorted(users.items()):
            print(username, user["role"], ",".join(user.get("rooms", [])))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
