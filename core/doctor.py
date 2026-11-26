"""
System Doctor: Pre-Flight & Runtime System Diagnostics.
Проверяет целостность SQLite баз данных, состояние WhatsApp Bridge,
доступность внешних AI/Telegram API, lock-файлы и окружение.

Запуск через CLI:
    python -m core.doctor
    python -m core.doctor --strict
    python -m core.doctor --json
"""

import sys
import os
import json
import time
import socket
import sqlite3
import urllib.request
import urllib.error
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field, asdict
from dotenv import load_dotenv

load_dotenv()

# Безопасный UTF-8 вывод для Windows консоли
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ── МОДЕЛИ РЕЗУЛЬТАТОВ ДИАГНОСТИКИ ──────────────────────────────────────────

@dataclass
class CheckResult:
    category: str
    name: str
    passed: bool
    severity: str  # "CRITICAL", "WARNING", "INFO"
    detail: str
    latency_ms: Optional[float] = None
    recommendation: Optional[str] = None

@dataclass
class DoctorReport:
    timestamp: float = field(default_factory=time.time)
    health_score: float = 100.0  # 0 to 100
    total_checks: int = 0
    passed_checks: int = 0
    failed_critical: int = 0
    failed_warnings: int = 0
    checks: List[CheckResult] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "health_score": round(self.health_score, 1),
            "total_checks": self.total_checks,
            "passed_checks": self.passed_checks,
            "failed_critical": self.failed_critical,
            "failed_warnings": self.failed_warnings,
            "checks": [asdict(c) for c in self.checks]
        }


# ── ПРОВЕРКИ SQLITE БАЗ ДАННЫХ ───────────────────────────────────────────────

def check_sqlite_databases(project_root: str) -> List[CheckResult]:
    results = []
    db_names = ["crm.db", "gladkaya.db", "test.db"]

    # Автоматическое обнаружение баз данных динамических тенантов
    tenants_dir = os.path.join(project_root, "tenants")
    if os.path.isdir(tenants_dir):
        for f in sorted(os.listdir(tenants_dir)):
            if f.endswith(".db"):
                rel_path = os.path.join("tenants", f)
                if rel_path not in db_names:
                    db_names.append(rel_path)

    for db_name in db_names:
        db_path = os.path.join(project_root, db_name)
        if not os.path.exists(db_path):
            results.append(CheckResult(
                category="Database",
                name=f"SQLite: {db_name} file exists",
                passed=False,
                severity="WARNING",
                detail=f"Файл {db_name} не найден в корне проекта",
                recommendation=f"База данных {db_name} будет инициализирована при первом обращении."
            ))
            continue

        start_t = time.perf_counter()
        try:
            conn = sqlite3.connect(db_path, timeout=3.0)
            cursor = conn.cursor()

            # 1. PRAGMA integrity_check
            cursor.execute("PRAGMA integrity_check;")
            row = cursor.fetchone()
            latency = (time.perf_counter() - start_t) * 1000

            if row and row[0] == "ok":
                results.append(CheckResult(
                    category="Database",
                    name=f"SQLite: {db_name} integrity",
                    passed=True,
                    severity="CRITICAL",
                    detail=f"PRAGMA integrity_check = OK ({os.path.getsize(db_path) // 1024} KB)",
                    latency_ms=round(latency, 2)
                ))
            else:
                results.append(CheckResult(
                    category="Database",
                    name=f"SQLite: {db_name} integrity",
                    passed=False,
                    severity="CRITICAL",
                    detail=f"PRAGMA integrity_check FAILED: {row}",
                    latency_ms=round(latency, 2),
                    recommendation=f"Восстановите базу {db_name} из резервной копии!"
                ))

            # 2. PRAGMA journal_mode (WAL check)
            cursor.execute("PRAGMA journal_mode;")
            j_mode = cursor.fetchone()
            current_mode = (j_mode[0] if j_mode else "").upper()
            if current_mode == "WAL":
                results.append(CheckResult(
                    category="Database",
                    name=f"SQLite: {db_name} WAL Mode",
                    passed=True,
                    severity="WARNING",
                    detail="WAL (Write-Ahead Logging) активен, конкурентный доступ защищен"
                ))
            else:
                results.append(CheckResult(
                    category="Database",
                    name=f"SQLite: {db_name} WAL Mode",
                    passed=False,
                    severity="WARNING",
                    detail=f"Текущий режим: {current_mode} (рекомендуется WAL)",
                    recommendation=f"Выполните PRAGMA journal_mode=WAL для исключения блокировок базы."
                ))

            conn.close()
        except Exception as e:
            results.append(CheckResult(
                category="Database",
                name=f"SQLite: {db_name} connection",
                passed=False,
                severity="CRITICAL",
                detail=f"Ошибка открытия {db_name}: {e}",
                recommendation="Проверьте права доступа и наличие lock-файлов SQLite."
            ))

    return results


# ── ПРОВЕРКИ WHATSAPP МОСТА & CHROMIUM ───────────────────────────────────────

def _check_auth_lockfiles(project_root: str) -> CheckResult:
    auth_dir = os.path.join(project_root, "whatsapp_bridge", ".wwebjs_auth")
    if not os.path.exists(auth_dir):
        auth_dir = os.path.join(project_root, ".wwebjs_auth")

    found_stale_locks = []
    if os.path.exists(auth_dir):
        for root, _, files in os.walk(auth_dir):
            for file in files:
                if file.startswith("Singleton") or file == "lockfile" or file == "DevToolsActivePort":
                    found_stale_locks.append(os.path.join(root, file))

    if found_stale_locks:
        return CheckResult(
            category="WhatsApp", name="Stale Lockfiles Check", passed=False, severity="WARNING",
            detail=f"Обнаружено {len(found_stale_locks)} lock-файлов в папке сессии",
            recommendation="При зависании сессии очистите lock-файлы или вызовите reset-session."
        )
    return CheckResult(
        category="WhatsApp", name="Stale Lockfiles Check", passed=True, severity="INFO",
        detail="Папка сессии свободна от висячих lock-файлов"
    )


def _check_chromium_fingerprint(project_root: str) -> List[CheckResult]:
    index_path = os.path.join(project_root, "whatsapp_bridge", "index.js")
    if not os.path.exists(index_path):
        return []
    try:
        with open(index_path, "r", encoding="utf-8") as f:
            content = f.read()
        if "Windows NT 10.0" in content and "Win32" in content:
            return [CheckResult(
                category="WhatsApp", name="Chromium Fingerprint & Anti-Bot", passed=True, severity="CRITICAL",
                detail="User-Agent настроен под Windows 10 Chrome, platform spoofed (Win32)"
            )]
        elif "Linux x86_64" in content:
            return [CheckResult(
                category="WhatsApp", name="Chromium Fingerprint & Anti-Bot", passed=False, severity="CRITICAL",
                detail="Внимание! Обнаружен Linux User-Agent. Meta блокирует привязку Linux клиентов!",
                recommendation="Замените User-Agent на Windows 10 Chrome для предотвращения блокировок."
            )]
        else:
            return [CheckResult(
                category="WhatsApp", name="Chromium Fingerprint & Anti-Bot", passed=True, severity="INFO",
                detail="Пользовательский User-Agent активен"
            )]
    except Exception as e:
        return [CheckResult(
            category="WhatsApp", name="Chromium Config Check", passed=False, severity="WARNING",
            detail=f"Не удалось прочитать whatsapp_bridge/index.js: {e}"
        )]


def _check_bridge_http_gateway() -> CheckResult:
    bridge_urls = [
        os.getenv("WHATSAPP_BRIDGE_URL", "").rstrip("/"),
        "http://localhost:3001",
        "http://localhost:3002",
        "http://156-67-63-13.nip.io:3002"
    ]
    bridge_urls = [u for u in dict.fromkeys(bridge_urls) if u]

    for b_url in bridge_urls:
        status_url = f"{b_url}/status"
        start_t = time.perf_counter()
        try:
            req = urllib.request.Request(status_url, headers={"User-Agent": "AIDoctor/1.0"})
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode())
                    latency = (time.perf_counter() - start_t) * 1000
                    st = data.get("status", "UNKNOWN")
                    phone = data.get("phone") or "Не авторизован"
                    resp_ok = data.get("is_responsive", True)
                    return CheckResult(
                        category="WhatsApp", name="WhatsApp Bridge Gateway Health", passed=True, severity="CRITICAL",
                        detail=f"Bridge доступен на {b_url} [Статус: {st}, Тел: {phone}, Responsive: {resp_ok}]",
                        latency_ms=round(latency, 2)
                    )
        except Exception:
            continue

    return CheckResult(
        category="WhatsApp", name="WhatsApp Bridge Gateway Health", passed=False, severity="WARNING",
        detail="Локальный мост WhatsApp Bridge недоступен по портам 3001/3002",
        recommendation="Запустите мост через docker-compose up -d whatsapp-bridge или node index.js"
    )


def _check_meta_endpoint() -> CheckResult:
    start_t = time.perf_counter()
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(3.0)
        sock.connect(("web.whatsapp.com", 443))
        sock.close()
        latency = (time.perf_counter() - start_t) * 1000
        return CheckResult(
            category="WhatsApp", name="Meta WhatsApp WebSocket Endpoint", passed=True, severity="CRITICAL",
            detail="web.whatsapp.com:443 доступен напрямую", latency_ms=round(latency, 2)
        )
    except Exception as direct_err:
        proxy = os.getenv("WHATSAPP_PROXY") or os.getenv("TELEGRAM_PROXY") or "http://172.17.0.1:10809"
        if proxy:
            try:
                req = urllib.request.Request("https://web.whatsapp.com", headers={"User-Agent": "AIDoctor/1.0"})
                proxy_handler = urllib.request.ProxyHandler({'https': proxy, 'http': proxy})
                opener = urllib.request.build_opener(proxy_handler)
                with opener.open(req, timeout=5.0) as resp:
                    latency = (time.perf_counter() - start_t) * 1000
                    return CheckResult(
                        category="WhatsApp", name="Meta WhatsApp WebSocket Endpoint", passed=True, severity="CRITICAL",
                        detail=f"web.whatsapp.com:443 доступен через прокси {proxy} (HTTP {resp.status})", latency_ms=round(latency, 2)
                    )
            except Exception:
                pass
        return CheckResult(
            category="WhatsApp", name="Meta WhatsApp WebSocket Endpoint", passed=False, severity="CRITICAL",
            detail=f"Не удается подключиться к web.whatsapp.com:443: {direct_err}",
            recommendation="Провайдер или файрвол блокирует доступ к Meta/WhatsApp! Включите WHATSAPP_PROXY на сервере."
        )


def check_whatsapp_bridge(project_root: str) -> List[CheckResult]:
    results = [_check_auth_lockfiles(project_root)]
    results.extend(_check_chromium_fingerprint(project_root))
    results.append(_check_bridge_http_gateway())
    results.append(_check_meta_endpoint())
    return results


# ── ПРОВЕРКИ ВНЕШНИХ AI & TELEGRAM ПРОВАЙДЕРОВ ───────────────────────────────

def check_external_providers() -> List[CheckResult]:
    results = []

    # 1. DeepSeek / AITunnel
    api_key = os.getenv("AITUNNEL_API_KEY") or os.getenv("DEEPSEEK_API_KEY", "")
    if not api_key:
        results.append(CheckResult(
            category="AI Provider",
            name="DeepSeek / AITunnel API Key",
            passed=False,
            severity="CRITICAL",
            detail="Ключ DEEPSEEK_API_KEY / AITUNNEL_API_KEY не установлен в .env",
            recommendation="Добавьте действительный API-ключ в файл .env"
        ))
    else:
        results.append(CheckResult(
            category="AI Provider",
            name="DeepSeek / AITunnel API Key",
            passed=True,
            severity="CRITICAL",
            detail=f"Ключ обнаружен ({api_key[:6]}...{api_key[-4:]})"
        ))

    # 2. Telegram Bot API
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    if not tg_token:
        results.append(CheckResult(
            category="Telegram",
            name="Telegram Bot Token",
            passed=False,
            severity="WARNING",
            detail="TELEGRAM_BOT_TOKEN не задан в .env",
            recommendation="Установите токен бота для получения алертов и работы Telegram-канала."
        ))
    else:
        start_t = time.perf_counter()
        try:
            tg_proxy = os.getenv("TELEGRAM_PROXY")
            if tg_proxy:
                proxy_handler = urllib.request.ProxyHandler({"https": tg_proxy, "http": tg_proxy})
                opener = urllib.request.build_opener(proxy_handler)
            else:
                opener = urllib.request.build_opener()
            req = urllib.request.Request(f"https://api.telegram.org/bot{tg_token}/getMe")
            with opener.open(req, timeout=3.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode())
                    username = data.get("result", {}).get("username", "Unknown")
                    latency = (time.perf_counter() - start_t) * 1000
                    results.append(CheckResult(
                        category="Telegram",
                        name="Telegram Bot Token & Connectivity",
                        passed=True,
                        severity="CRITICAL",
                        detail=f"Бот @{username} активен и отвечает",
                        latency_ms=round(latency, 2)
                    ))
                else:
                    results.append(CheckResult(
                        category="Telegram",
                        name="Telegram Bot Token & Connectivity",
                        passed=False,
                        severity="CRITICAL",
                        detail=f"Telegram API ответил кодом {resp.status}",
                        recommendation="Проверьте правильность TELEGRAM_BOT_TOKEN в BotFather."
                    ))
        except Exception as e:
            results.append(CheckResult(
                category="Telegram",
                name="Telegram Bot Token & Connectivity",
                passed=False,
                severity="WARNING",
                detail=f"Сетевая ошибка проверки Telegram: {e}",
                recommendation="Проверьте доступность api.telegram.org с хоста."
            ))

    # 3. Наличие получателей системных алертов
    admin_chats = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "") or os.getenv("TELEGRAM_ALERT_CHAT_IDS", "")
    if admin_chats:
        results.append(CheckResult(
            category="Alerting",
            name="Admin Alert Channels",
            passed=True,
            severity="INFO",
            detail=f"Настроены чаты оповещений: {admin_chats}"
        ))
    else:
        results.append(CheckResult(
            category="Alerting",
            name="Admin Alert Channels",
            passed=False,
            severity="WARNING",
            detail="TELEGRAM_ADMIN_CHAT_ID не задан. При отвале WhatsApp уведомления не придут!",
            recommendation="Укажите TELEGRAM_ADMIN_CHAT_ID для мгновенных уведомлений о сбоях."
        ))

    return results


# ── ПРОВЕРКИ МЕССЕНДЖЕРА MAX И БЕЗОПАСНОСТИ ─────────────────────────────────

def check_max_platform() -> List[CheckResult]:
    results = []
    # 1. MAX Bot API
    maxbot_token = os.getenv("MAXBOT_API_TOKEN") or os.getenv("MAX_BOT_TOKEN")
    if maxbot_token:
        results.append(CheckResult(
            category="MAX Platform",
            name="MAX Bot API Token",
            passed=True,
            severity="INFO",
            detail=f"Токен MAX Bot настроен ({maxbot_token[:6]}...)"
        ))

    # 2. MAX Personal Bridge (порт 8004 или контейнер max-bridge-test)
    max_bridge_url = os.getenv("MAX_BRIDGE_URL", "http://localhost:8004").rstrip("/")
    try:
        req = urllib.request.Request(f"{max_bridge_url}/health", headers={"User-Agent": "AIDoctor/1.0"})
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            if resp.status == 200:
                results.append(CheckResult(
                    category="MAX Platform",
                    name="MAX Personal Bridge Health",
                    passed=True,
                    severity="INFO",
                    detail=f"Bridge доступен на {max_bridge_url}"
                ))
    except Exception:
        pass

    return results


def check_security_and_compliance() -> List[CheckResult]:
    results = []
    env_name = os.getenv("ENV", "development").lower()
    session_secret = os.getenv("SESSION_SECRET_KEY", "")

    if not session_secret:
        if env_name == "production":
            results.append(CheckResult(
                category="Security",
                name="Session Secret & HMAC Key",
                passed=False,
                severity="CRITICAL",
                detail="SESSION_SECRET_KEY не задан в .env для продакшена!",
                recommendation="Сгенерируйте и установите стойкий SESSION_SECRET_KEY для защиты кук и HMAC QR-токенов."
            ))
        else:
            results.append(CheckResult(
                category="Security",
                name="Session Secret & HMAC Key",
                passed=True,
                severity="INFO",
                detail="SESSION_SECRET_KEY не задан (активен временный ключ разработки)"
            ))
    else:
        results.append(CheckResult(
            category="Security",
            name="Session Secret & HMAC Key",
            passed=True,
            severity="INFO",
            detail="Стойкий ключ сессий и HMAC-подписей активен"
        ))

    return results


# ── ГЛАВНЫЙ ОРКЕСТРАТОР ДИАГНОСТИКИ ──────────────────────────────────────────

def diagnose_system(project_root: Optional[str] = None) -> DoctorReport:
    """
    Запускает полный цикл проверок и формирует диагностический отчет.
    """
    if not project_root:
        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    report = DoctorReport()
    
    # Сбор результатов по всем категориям
    all_checks: List[CheckResult] = []
    all_checks.extend(check_sqlite_databases(project_root))
    all_checks.extend(check_whatsapp_bridge(project_root))
    all_checks.extend(check_max_platform())
    all_checks.extend(check_external_providers())
    all_checks.extend(check_security_and_compliance())

    report.checks = all_checks
    report.total_checks = len(all_checks)
    
    # Подсчет статистики и Health Score
    critical_weight = 15.0
    warning_weight = 5.0
    penalty = 0.0

    for c in all_checks:
        if c.passed:
            report.passed_checks += 1
        else:
            if c.severity == "CRITICAL":
                report.failed_critical += 1
                penalty += critical_weight
            elif c.severity == "WARNING":
                report.failed_warnings += 1
                penalty += warning_weight

    report.health_score = max(0.0, 100.0 - penalty)
    return report


# ── CLI РЕНДЕРИНГ И ВЫВОД В ТЕРМИНАЛ ─────────────────────────────────────────

def print_cli_report(report: DoctorReport, use_color: bool = True):
    GREEN = "\033[92m" if use_color else ""
    YELLOW = "\033[93m" if use_color else ""
    RED = "\033[91m" if use_color else ""
    BOLD = "\033[1m" if use_color else ""
    RESET = "\033[0m" if use_color else ""

    print(f"\n{BOLD}=============================================================={RESET}")
    print(f"{BOLD}SYSTEM DOCTOR: ПРЕВЕНТИВНАЯ ДИАГНОСТИКА СИСТЕМЫ{RESET}")
    print(f"{BOLD}=============================================================={RESET}\n")

    current_cat = None
    for c in report.checks:
        if c.category != current_cat:
            current_cat = c.category
            print(f"\n{BOLD}[{current_cat}]{RESET}")

        latency_str = f" ({c.latency_ms} ms)" if c.latency_ms is not None else ""
        if c.passed:
            status_badge = f"{GREEN}[PASS]{RESET}"
            print(f"  {status_badge} {c.name}{latency_str}")
            if c.detail:
                print(f"         {c.detail}")
        else:
            if c.severity == "CRITICAL":
                status_badge = f"{RED}[FAIL CRITICAL]{RESET}"
            elif c.severity == "WARNING":
                status_badge = f"{YELLOW}[WARN]{RESET}"
            else:
                status_badge = f"[INFO]"

            print(f"  {status_badge} {c.name}{latency_str}")
            print(f"         {c.detail}")
            if c.recommendation:
                print(f"         {BOLD}Рекомендация:{RESET} {c.recommendation}")

    # Сводный итог
    score_color = GREEN if report.health_score >= 85 else (YELLOW if report.health_score >= 65 else RED)
    print(f"\n{BOLD}--------------------------------------------------------------{RESET}")
    print(f"{BOLD}ИТОГОВЫЙ ИНДЕКС ЗДОРОВЬЯ СИСТЕМЫ:{RESET} {score_color}{BOLD}{report.health_score}%{RESET}")
    print(f"   Всего проверок: {report.total_checks} | Успешно: {report.passed_checks} | "
          f"Критических ошибок: {report.failed_critical} | Предупреждений: {report.failed_warnings}")
    print(f"{BOLD}--------------------------------------------------------------{RESET}\n")


def main():
    use_json = "--json" in sys.argv
    strict_mode = "--strict" in sys.argv

    report = diagnose_system()

    if use_json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        print_cli_report(report)

    if strict_mode and report.failed_critical > 0:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
