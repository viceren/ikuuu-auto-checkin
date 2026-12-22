"""
登录邮箱验证码 — 通过 IMAP 自动读取 iKuuu 发来的 8 位验证码

背景
----
iKuuu 自 2026-09 起对「陌生 IP 登录」要求邮箱二次验证：提交账号密码后，
站点向账号邮箱发送一封含 8 位数字的邮件（发件人 ``no-reply@ikuuu.cc``，
主题「iKuuu VPN- 异常登录验证」），必须回填后才能拿到会话 Cookie。
GitHub Actions 的美国 IP **必然触发**这一步，因此它是 Actions 自动登录的必经门槛。

配置（全部走环境变量，不要写进仓库）
------------------------------------
    IKUUU_MAIL_AUTHCODE   邮箱 IMAP 授权码（QQ/163/126 叫授权码，Gmail 叫应用专用密码）
    IKUUU_MAIL_USER       收信邮箱，默认与登录邮箱 IKUUU_EMAIL 相同
    IKUUU_MAIL_HOST       可选；自动识别不到的邮箱需手动填 IMAP 服务器
    IKUUU_MAIL_TIMEOUT    等待邮件的超时秒数，默认 150

只依赖标准库（imaplib / email）。
"""
from __future__ import annotations

import email
import imaplib
import logging
import re
import time
from email.header import decode_header
from email.message import Message
from typing import Optional

logger = logging.getLogger("mail_code")

# 常见邮箱的 IMAP 服务器；未列出的需手动设置 IKUUU_MAIL_HOST
IMAP_HOSTS = {
    "qq.com": "imap.qq.com",
    "foxmail.com": "imap.qq.com",
    "exmail.qq.com": "imap.exmail.qq.com",
    "163.com": "imap.163.com",
    "126.com": "imap.126.com",
    "yeah.net": "imap.yeah.net",
    "gmail.com": "imap.gmail.com",
    "outlook.com": "outlook.office365.com",
    "hotmail.com": "outlook.office365.com",
    "live.com": "outlook.office365.com",
    "yahoo.com": "imap.mail.yahoo.com",
    "icloud.com": "imap.mail.me.com",
    "sina.com": "imap.sina.com.cn",
    "sina.cn": "imap.sina.com.cn",
    "sohu.com": "imap.sohu.com",
    "139.com": "imap.139.com",
    "aliyun.com": "imap.aliyun.com",
}

# 可能收到验证码的目录（含垃圾箱）
FOLDERS = ("INBOX", "Junk", "Spam", "[Gmail]/Spam", "&UXZO1mWHTvZZOQ-/", "垃圾邮件")

SENDER_HINTS = ("no-reply@ikuuu", "ikuuu")
CODE_RE = re.compile(r"(?<!\d)(\d{8})(?!\d)")


def guess_host(address: str) -> str:
    domain = (address or "").rsplit("@", 1)[-1].lower()
    return IMAP_HOSTS.get(domain, "")


def _connect(user: str, password: str, host: Optional[str] = None,
             port: int = 993, timeout: int = 20) -> imaplib.IMAP4_SSL:
    host = host or guess_host(user)
    if not host:
        raise RuntimeError(
            f"无法识别 {user} 的 IMAP 服务器，请设置 IKUUU_MAIL_HOST"
        )
    box = imaplib.IMAP4_SSL(host, port, timeout=timeout)
    box.login(user, password)
    return box


def _decode(value: str) -> str:
    if not value:
        return ""
    parts = []
    for text, charset in decode_header(value):
        if isinstance(text, bytes):
            parts.append(text.decode(charset or "utf-8", errors="replace"))
        else:
            parts.append(text)
    return "".join(parts)


def _body(msg: Message) -> str:
    """提取邮件正文（纯文本优先，HTML 去标签）。"""
    texts: list[str] = []
    for part in msg.walk():
        if part.get_content_maintype() == "multipart":
            continue
        payload = part.get_payload(decode=True)
        if payload is None:
            continue
        charset = part.get_content_charset() or "utf-8"
        text = payload.decode(charset, errors="replace")
        if part.get_content_type() == "text/html":
            text = re.sub(r"<[^>]+>", " ", text)
        texts.append(text)
    return "\n".join(texts)


def _uids(box: imaplib.IMAP4_SSL, folder: str) -> list[int]:
    typ, _ = box.select(f'"{folder}"', readonly=True)
    if typ != "OK":
        return []
    typ, data = box.uid("SEARCH", None, "ALL")
    raw = data[0].split() if data and data[0] else []
    return [int(u) for u in raw if u.isdigit()]


def baseline(user: str, password: str, host: Optional[str] = None) -> dict[str, int]:
    """记录各目录当前最大 UID；之后只接受比它更大的邮件，避免读到旧验证码。"""
    try:
        box = _connect(user, password, host)
    except Exception as e:  # noqa: BLE001
        logger.warning("连接邮箱失败（无法记录基线）: %s", e)
        return {}
    try:
        result: dict[str, int] = {}
        for folder in FOLDERS:
            uids = _uids(box, folder)
            if uids:
                result[folder] = max(uids)
        return result
    finally:
        try:
            box.logout()
        except Exception:  # noqa: BLE001
            pass


def _scan(box: imaplib.IMAP4_SSL, folder: str, base: int,
          strict: bool = True) -> Optional[str]:
    uids = [u for u in _uids(box, folder) if u > base]
    for uid in reversed(uids):
        typ, data = box.uid("FETCH", str(uid), "(RFC822)")
        if typ != "OK" or not data or not isinstance(data[0], tuple):
            continue
        msg = email.message_from_bytes(data[0][1])
        sender = _decode(msg.get("From", ""))
        subject = _decode(msg.get("Subject", ""))
        body = _body(msg)
        # 严格模式：发件人或正文必须对得上 iKuuu，避免误读别的邮件
        if strict and not any(h in (sender + body).lower() for h in SENDER_HINTS):
            continue
        match = CODE_RE.search(body) or CODE_RE.search(subject)
        if match:
            logger.info("在 %s 读到验证码邮件（发件人=%s）", folder, sender)
            return match.group(1)
    return None


def fetch_code(user: str, password: str, base: Optional[dict[str, int]] = None,
               host: Optional[str] = None, timeout: int = 150) -> Optional[str]:
    """轮询邮箱，直到读到比基线新的 8 位验证码；超时返回 None。"""
    base = base or {}
    started = time.time()
    deadline = started + timeout
    while time.time() < deadline:
        # 超过 60 秒仍没匹配到本站发件人时，放宽为「任意含 8 位数字的新邮件」，
        # 以免站点更换发信地址后一直等不到
        strict = (time.time() - started) < 60
        if not strict:
            logger.debug("放宽发件人限制")
        try:
            box = _connect(user, password, host)
            try:
                for folder in FOLDERS:
                    code = _scan(box, folder, base.get(folder, 0), strict=strict)
                    if code:
                        return code
            finally:
                try:
                    box.logout()
                except Exception:  # noqa: BLE001
                    pass
        except Exception as e:  # noqa: BLE001
            logger.warning("IMAP 读取失败，稍后重试: %s", e)
        time.sleep(5)
    return None


def is_configured() -> tuple[bool, str]:
    """检查邮箱读取是否已配置。返回 (就绪, 提示)。"""
    import os

    authcode = (os.environ.get("IKUUU_MAIL_AUTHCODE") or "").strip()
    if not authcode:
        return False, "未设置 IKUUU_MAIL_AUTHCODE（邮箱 IMAP 授权码）"
    return True, "已配置"
