"""
ikuuu 自动签到 - Cookie 版
从 config.json 或环境变量读取 Cookie，直接签到
Cookie 过期时需手动更新，不再自动登录
"""
import json
import logging
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import requests

# ── 可配置常量 ──────────────────────────────────────────────
# 注意：ikuuu 的域名会不定期更换，旧域名会变成一个"最新域名"公告页。
# 域名变更时用 IKUUU_BASE_URL 环境变量覆盖，或运行 find_domain.py 探测最新域名。
BASE_URL = os.environ.get('IKUUU_BASE_URL') or 'https://ikuuu.top'
REQUEST_TIMEOUT = int(os.environ.get('IKUUU_TIMEOUT', '15'))
MAX_RETRIES = int(os.environ.get('IKUUU_MAX_RETRIES', '3'))
RETRY_BACKOFF = float(os.environ.get('IKUUU_RETRY_BACKOFF', '2.0'))

USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
    'AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/120.0.0.0 Safari/537.36'
)

# 签到记录文件（防止同一天重复签到）
CHECKIN_LOG = Path(__file__).parent / '.checkin_log'

# 自动登录兜底：默认启用（本机与 GitHub Actions 都可）。
# Actions 上靠 CLIP（88MB，CPU 推理）解九宫格；配了 IKUUU_EMAIL/IKUUU_PASSWORD 才真正生效。
# 如需关闭，设 IKUUU_AUTO_LOGIN=0。
AUTO_LOGIN_ENABLED = (
    os.environ.get('IKUUU_AUTO_LOGIN', '1').strip().lower()
    not in ('0', 'false', 'no', 'off')
)

# ── 日志 ─────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
)
logger = logging.getLogger(__name__)


def parse_cookie(cookie_str: str) -> dict[str, str]:
    """将 Cookie 字符串解析为 dict"""
    cookies: dict[str, str] = {}
    if not cookie_str or not cookie_str.strip():
        return cookies
    for item in cookie_str.split(';'):
        item = item.strip()
        if '=' in item:
            k, v = item.split('=', 1)
            cookies[k.strip()] = v.strip()
    return cookies


def get_cookie() -> str:
    """从环境变量或 config.json 读取 Cookie 字符串"""
    cookie_str = os.environ.get('IKUUU_COOKIE', '')
    if cookie_str:
        return cookie_str

    try:
        with open('config.json', 'r', encoding='utf-8') as f:
            config = json.load(f)
        cookie_str = config.get('cookie', '') or config.get('cookie_str', '')
    except FileNotFoundError:
        pass
    except json.JSONDecodeError as e:
        logger.error('config.json JSON 格式错误: %s', e)

    return cookie_str


def build_session(cookie_str: str) -> requests.Session:
    """根据 Cookie 构建带默认 Headers 的 Session"""
    sess = requests.Session()
    sess.headers.update({
        'User-Agent': USER_AGENT,
        'Origin': BASE_URL,
        'Referer': f'{BASE_URL}/user',
        'X-Requested-With': 'XMLHttpRequest',
    })
    cookies = parse_cookie(cookie_str)
    sess.cookies.update(cookies)
    return sess


def request_with_retry(
    method: str,
    url: str,
    session: requests.Session,
    **kwargs: object,
) -> requests.Response:
    """带指数退避重试的 HTTP 请求"""
    timeout: int = kwargs.pop('timeout', REQUEST_TIMEOUT)  # type: ignore[assignment]
    last_exception: Optional[Exception] = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = session.request(method, url, timeout=timeout, **kwargs)  # type: ignore[arg-type]
            return resp
        except (requests.ConnectionError, requests.Timeout) as e:
            last_exception = e
            if attempt < MAX_RETRIES:
                delay = RETRY_BACKOFF ** attempt
                logger.warning(
                    '请求失败 (尝试 %d/%d): %s，%ds 后重试...',
                    attempt, MAX_RETRIES, e, delay,
                )
                time.sleep(delay)
        except requests.RequestException:
            # 非网络错误不重试，直接抛出
            raise

    raise last_exception  # type: ignore[misc]


def validate_cookie(sess: requests.Session) -> tuple[bool, str]:
    """验证 Cookie 是否有效，返回 (有效, 诊断信息)"""
    try:
        r = request_with_retry(
            'GET', f'{BASE_URL}/user', sess, allow_redirects=False,
        )
        location = r.headers.get('Location', '')

        if r.status_code in (302, 301) and 'login' in location:
            return False, f'重定向到登录页 (HTTP {r.status_code})'

        if r.status_code == 200:
            # 注意：服务器未在 Content-Type 里声明 charset 时，requests 会按
            # ISO-8859-1 解码 r.text，中文会变成乱码，导致关键词匹配失效。
            # 因此这里统一按 UTF-8 解码原始字节再判断。
            text = r.content.decode('utf-8', errors='replace')
            text_lower = text.lower()

            # ── 域名失效检测（优先级最高）──
            # 旧域名会变成一个"最新域名"公告页；此时并非 Cookie 失效，
            # 而是站点换域名了，处理方式完全不同，必须区分开。
            if ('最新域名' in text
                    or '主要域名' in text
                    or '备用域名' in text):
                return False, (
                    '当前域名已失效，返回的是"最新域名"公告页！'
                    '这不是 Cookie 问题——请更新 BASE_URL：'
                    '运行 python find_domain.py 探测最新域名，'
                    '或设置 IKUUU_BASE_URL 环境变量'
                )

            # Cloudflare 拦截检测
            if 'cloudflare' in text_lower and 'just a moment' in text_lower:
                return False, '被 Cloudflare 拦截（可能需要更换 IP 或等待）'
            if 'cf-browser-verification' in text_lower:
                return False, '触发 Cloudflare 浏览器验证'
            # 检查页面是否仍是登录表单
            if 'login' in text_lower and '<form' in text_lower:
                return False, '页面仍为登录表单（Cookie 可能已失效）'
            return True, '有效'

        return False, f'HTTP {r.status_code}，非预期状态码'
    except requests.ConnectionError as e:
        return False, f'网络连接失败: {e}'
    except requests.Timeout:
        return False, f'请求超时 ({REQUEST_TIMEOUT}s)'
    except requests.RequestException as e:
        return False, f'请求异常: {e}'


def do_checkin(sess: requests.Session) -> dict:
    """执行签到，返回签到结果 JSON"""
    # 必须 allow_redirects=False：Cookie 失效时服务端会 302 重定向到登录页，
    # 若跟随则会拿到登录页 HTML，导致下方 r.json() 抛 ValueError，
    # 报错退化成含糊的「签到异常: Expecting value」，掩盖真实原因。
    r = request_with_retry(
        'POST', f'{BASE_URL}/user/checkin', sess, allow_redirects=False,
    )
    if r.status_code in (301, 302):
        location = r.headers.get('Location', '')
        if 'login' in location:
            raise RuntimeError(
                'Cookie 已失效：签到接口重定向到登录页 (HTTP %d -> %s)。'
                '请刷新 Cookie：运行 python refresh_cookie.py，'
                '或在浏览器登录后更新 config.json / IKUUU_COOKIE Secret'
                % (r.status_code, location)
            )
        raise RuntimeError(
            '签到接口返回非常规重定向 (HTTP %d -> %s)'
            % (r.status_code, location)
        )
    try:
        return r.json()  # type: ignore[no-any-return]
    except ValueError:
        logger.error(
            '签到响应非 JSON (HTTP %d): %s', r.status_code, r.text[:200],
        )
        raise


def interpret_result(result: dict) -> tuple[bool, str]:
    """解析签到结果，返回 (成功, 消息)"""
    ret = result.get('ret', -1)
    msg = result.get('msg', '')

    if ret == 1:
        return True, f'签到成功! {msg}'
    if ret == 0:
        if '已经签到' in msg or 'already' in msg.lower():
            return True, '今日已签到，无需重复'
        return False, f'签到失败: {msg}'
    return False, f'未知响应码 ret={ret}: {result}'


def already_checked_in_today() -> bool:
    """检查今天是否已经签到成功过（通过本地记录文件）"""
    if not CHECKIN_LOG.exists():
        return False
    try:
        last_date = CHECKIN_LOG.read_text(encoding='utf-8').strip()
        return last_date == str(date.today())
    except (OSError, UnicodeDecodeError):
        return False


def mark_checked_in() -> None:
    """记录今日签到成功"""
    CHECKIN_LOG.write_text(str(date.today()), encoding='utf-8')


def write_github_summary(lines: list[str]) -> None:
    """如果运行在 GitHub Actions 中，附加内容到 step summary"""
    summary_file = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary_file:
        with open(summary_file, 'a', encoding='utf-8') as f:
            for line in lines:
                f.write(line + '\n')


def _persist_cookie(cookie_str: str) -> None:
    """把新 Cookie 落盘：本地 config.json + GitHub Secret（按可用性）。"""
    try:
        import auto_login

        auto_login.save_cookie_to_config(cookie_str)
    except Exception as e:  # noqa: BLE001
        logger.warning('写入本地 config.json 失败: %s', e)

    try:
        import sync_secret

        config = sync_secret.load_config()
        ready, hint = sync_secret.check_prerequisites(config)
    except Exception as e:  # noqa: BLE001
        logger.warning('检查 GitHub 回写条件失败: %s', e)
        return

    if not ready:
        logger.info('未回写 GitHub Secret：%s', hint)
        return

    token = (os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN') or '')
    if token.startswith('ghs_'):
        # Actions 内置的 installation token 无法访问 Secrets API（403），
        # 配了 GH_PAT Secret 后工作流会优先注入 GH_PAT，此处才会继续。
        logger.info('未回写 GitHub Secret：Actions 内置 token 无 Secrets 写权限（配置 GH_PAT Secret 可启用）')
        return

    try:
        ok, message = sync_secret.push_cookie_secret(cookie_str, config)
    except Exception as e:  # noqa: BLE001
        logger.warning('回写 GitHub Secret 异常: %s', e)
        return

    if ok:
        logger.info(message)
    else:
        logger.error('回写 GitHub Secret 失败: %s', message)


def _try_auto_login(diagnostic: str) -> Optional[str]:
    """Cookie 缺失/失效时尝试自动登录拿新 Cookie；返回新 Cookie 或 None。"""
    if not AUTO_LOGIN_ENABLED:
        return None
    if '域名' in diagnostic:
        return None

    try:
        import auto_login
    except Exception as e:  # noqa: BLE001
        logger.warning('自动登录模块不可用: %s', e)
        return None

    email, password = auto_login.load_credentials()
    if not email or not password:
        logger.info(
            '未配置账号密码，跳过自动登录'
            '（设置 IKUUU_EMAIL / IKUUU_PASSWORD 可启用）'
        )
        return None

    logger.info('Cookie 不可用（%s），尝试自动登录刷新...', diagnostic)
    cookie, message = auto_login.run_login(email, password, BASE_URL)
    if not cookie:
        logger.error('自动登录失败: %s', message)
        return None

    logger.info('✓ 自动登录成功，已获取新 Cookie')
    _persist_cookie(cookie)
    return cookie


def main() -> None:
    """主签到流程"""
    logger.info('=== ikuuu 自动签到开始 ===')

    # ── 读取 Cookie ──
    cookie_str = get_cookie()
    if not cookie_str:
        logger.warning('未提供 Cookie，尝试自动登录...')
        cookie_str = _try_auto_login('未提供 Cookie') or ''
    if not cookie_str:
        logger.error(
            '未提供 Cookie'
            '（设置 IKUUU_COOKIE 环境变量，或在 config.json 中填入 cookie 字段；'
            '本机可配置 IKUUU_EMAIL / IKUUU_PASSWORD 启用自动登录）',
        )
        sys.exit(1)

    # ── 构建 Session ──
    sess = build_session(cookie_str)
    cookies_dict = parse_cookie(cookie_str)
    logger.info('使用 Cookie: email=%s', cookies_dict.get('email', '?'))

    # ── 验证 Cookie ──
    valid, diagnostic = validate_cookie(sess)
    if not valid:
        logger.error('Cookie 验证失败: %s', diagnostic)
        if '域名' in diagnostic:
            logger.error(
                '→ 这是域名问题，不是 Cookie 问题：'
                '运行 python find_domain.py 探测最新域名，'
                '并更新 IKUUU_BASE_URL'
            )
            sys.exit(1)

        new_cookie = _try_auto_login(diagnostic)
        if new_cookie:
            cookie_str = new_cookie
            sess = build_session(cookie_str)
            valid, diagnostic = validate_cookie(sess)

        if not valid:
            logger.error(
                '请手动更新 Cookie（运行 python refresh_cookie.py 刷新，'
                '或在浏览器登录后从开发者工具复制）'
            )
            sys.exit(1)
    logger.info('Cookie 有效 ✓ (%s)', diagnostic)

    # ── 防重复签到 ──
    if already_checked_in_today():
        logger.info('今日已签到（根据本地记录），跳过签到请求')
        write_github_summary([
            '## ✅ ikuuu 签到',
            '',
            f'- **状态**: 今日已签到（跳过）',
            f'- **时间**: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
        ])
        return

    # ── 执行签到 ──
    logger.info('执行签到...')
    try:
        result = do_checkin(sess)
        success, message = interpret_result(result)

        if success:
            logger.info('✓ %s', message)
            mark_checked_in()
            write_github_summary([
                '## ✅ ikuuu 签到',
                '',
                f'- **状态**: {message}',
                f'- **时间**: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
            ])
        else:
            logger.error('✗ %s', message)
            write_github_summary([
                '## ❌ ikuuu 签到失败',
                '',
                f'- **原因**: {message}',
                f'- **时间**: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
            ])
            sys.exit(1)
    except Exception as e:
        logger.error('签到异常: %s', e)
        sys.exit(1)
    finally:
        logger.info('=== ikuuu 自动签到结束 ===')


if __name__ == '__main__':
    main()