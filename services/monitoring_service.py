import os
import shutil
import time
import logging
import requests
from database import store
from core.config import get_telegram_token

logger = logging.getLogger("ai_admin")

def get_system_health_stats(
    disk_threshold: float = 90.0,
    ram_threshold: float = 95.0,
    cpu_threshold: float = 95.0
) -> tuple[int, dict]:
    """
    Собирает системные метрики VPS (диск, RAM, CPU) для Uptime Kuma и дашборда.
    Возвращает (http_status_code, response_dict).
    """
    # 1. Disk Usage
    try:
        db_path = "/app/crm.db" if os.path.exists("/app/crm.db") else os.getcwd()
        total, used, free = shutil.disk_usage(db_path)
        disk_percent = (used / total) * 100 if total > 0 else 0
        disk_stats = {
            "total_gb": round(total / (1024**3), 2),
            "used_gb": round(used / (1024**3), 2),
            "free_gb": round(free / (1024**3), 2),
            "percent": round(disk_percent, 1)
        }
    except Exception as e:
        logger.error(f"[Monitoring] Error checking disk usage: {e}")
        disk_stats = {"error": str(e), "percent": 0.0}

    # 2. RAM Usage
    ram_stats = {
        "total_mb": 0.0,
        "used_mb": 0.0,
        "free_mb": 0.0,
        "percent": 0.0
    }
    try:
        if os.path.exists("/proc/meminfo"):
            meminfo = {}
            with open("/proc/meminfo", "r") as f:
                for line in f:
                    parts = line.split(":")
                    if len(parts) == 2:
                        key = parts[0].strip()
                        val = parts[1].strip().split()[0]
                        meminfo[key] = int(val)
            
            total_kb = meminfo.get("MemTotal", 0)
            avail_kb = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
            used_kb = total_kb - avail_kb
            if total_kb > 0:
                ram_stats["total_mb"] = round(total_kb / 1024, 1)
                ram_stats["used_mb"] = round(used_kb / 1024, 1)
                ram_stats["free_mb"] = round(avail_kb / 1024, 1)
                ram_stats["percent"] = round((used_kb / total_kb) * 100, 1)
        else:
            # Fallback for Windows
            try:
                import ctypes
                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_uint),
                        ("dwMemoryLoad", ctypes.c_uint),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]
                stat = MEMORYSTATUSEX()
                stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
                ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
                total_mb = stat.ullTotalPhys / (1024 * 1024)
                avail_mb = stat.ullAvailPhys / (1024 * 1024)
                used_mb = total_mb - avail_mb
                ram_stats["total_mb"] = round(total_mb, 1)
                ram_stats["used_mb"] = round(used_mb, 1)
                ram_stats["free_mb"] = round(avail_mb, 1)
                ram_stats["percent"] = round(stat.dwMemoryLoad, 1)
            except Exception:
                pass
    except Exception as e:
        logger.error(f"[Monitoring] Error checking RAM usage: {e}")
        ram_stats["error"] = str(e)

    # 3. CPU Usage
    cpu_stats = {
        "percent": 0.0
    }
    try:
        if os.path.exists("/proc/stat"):
            def get_cpu_times():
                with open("/proc/stat", "r") as f:
                    line = f.readline()
                parts = [float(x) for x in line.split()[1:]]
                idle = parts[3] + parts[4]
                total = sum(parts)
                return idle, total

            idle1, total1 = get_cpu_times()
            time.sleep(0.1)
            idle2, total2 = get_cpu_times()
            
            idle_delta = idle2 - idle1
            total_delta = total2 - total1
            
            if total_delta > 0:
                cpu_percent = (1.0 - (idle_delta / total_delta)) * 100.0
                cpu_stats["percent"] = round(max(0.0, min(100.0, cpu_percent)), 1)
        else:
            # Fallback for Windows / non-proc environments
            try:
                import ctypes
                class FILETIME(ctypes.Structure):
                    _fields_ = [("dwLowDateTime", ctypes.c_uint), ("dwHighDateTime", ctypes.c_uint)]

                def ft_to_uint(ft):
                    return (ft.dwHighDateTime << 32) + ft.dwLowDateTime

                idle_time1 = FILETIME()
                kernel_time1 = FILETIME()
                user_time1 = FILETIME()
                ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle_time1), ctypes.byref(kernel_time1), ctypes.byref(user_time1))

                time.sleep(0.1)

                idle_time2 = FILETIME()
                kernel_time2 = FILETIME()
                user_time2 = FILETIME()
                ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle_time2), ctypes.byref(kernel_time2), ctypes.byref(user_time2))

                idle = ft_to_uint(idle_time2) - ft_to_uint(idle_time1)
                kernel = ft_to_uint(kernel_time2) - ft_to_uint(kernel_time1)
                user = ft_to_uint(user_time2) - ft_to_uint(user_time1)

                total = kernel + user
                if total > 0:
                    cpu_percent = ((total - idle) / total) * 100.0
                    cpu_stats["percent"] = round(max(0.0, min(100.0, cpu_percent)), 1)
            except Exception:
                pass
    except Exception as e:
        logger.error(f"[Monitoring] Error checking CPU usage: {e}")
        cpu_stats["error"] = str(e)

    # 4. Check thresholds and alert status
    alerts = []
    if disk_stats.get("percent", 0.0) >= disk_threshold:
        alerts.append(f"Disk usage {disk_stats.get('percent')}% exceeded threshold {disk_threshold}%")

    if ram_stats.get("percent", 0.0) >= ram_threshold:
        alerts.append(f"RAM usage {ram_stats.get('percent')}% exceeded threshold {ram_threshold}%")

    if cpu_stats.get("percent", 0.0) >= cpu_threshold:
        alerts.append(f"CPU usage {cpu_stats.get('percent')}% exceeded threshold {cpu_threshold}%")

    status_code = 500 if alerts else 200
    status_str = "unhealthy" if alerts else "healthy"

    response_payload = {
        "status": status_str,
        "timestamp": time.time(),
        "alerts": alerts,
        "metrics": {
            "disk": disk_stats,
            "ram": ram_stats,
            "cpu": cpu_stats
        },
        "thresholds": {
            "disk_percent": disk_threshold,
            "ram_percent": ram_threshold,
            "cpu_percent": cpu_threshold
        }
    }
    
    return status_code, response_payload


def test_telegram_connectivity(business_type: str = "cyberschool") -> dict:
    """
    Тестирует доступность внешних ресурсов (Google, Telegram Webhook, локальная БД сессий).
    """
    results = {}
    try:
        res = requests.get("https://google.com", timeout=2)
        results["google"] = {"status": "ok", "code": res.status_code}
    except Exception as e:
        results["google"] = {"status": "error", "error": str(e)}
        
    try:
        token = get_telegram_token(business_type)
        res = requests.get(f"https://api.telegram.org/bot{token}/getWebhookInfo", timeout=5)
        results["webhook_info"] = res.json()
    except Exception as e:
        results["webhook_info"] = {"status": "error", "error": str(e)}
        
    try:
        t0 = time.time()
        msgs = store.get_session_messages("tg_869947280")
        results["db_sessions"] = {"status": "ok", "msg_count": len(msgs), "latency_sec": round(time.time() - t0, 3)}
    except Exception as e:
        results["db_sessions"] = {"status": "error", "error": str(e)}
        
    return results
