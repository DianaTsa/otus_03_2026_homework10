import subprocess
import sys
from datetime import datetime
from collections import defaultdict
import os

MAX_NAME_LENGTH = 20


def get_ps_output():
    result = subprocess.run(
        ["ps", "aux"],
        capture_output=True,
        text=True,
        check=False,
    )

    if result.returncode == 0 and result.stdout.strip():
        first_line = result.stdout.split('\n')[0]
        if "USER" in first_line.upper() and "%CPU" in first_line.upper():
            return result.stdout

    result = subprocess.run(
        ["ps"],
        capture_output=True,
        text=True,
        check=False,
    )

    if result.returncode == 0 and result.stdout.strip():
        return result.stdout

    return ""


def parse_ps_output(raw_output: str) -> list[dict]:
    if not raw_output or not raw_output.strip():
        return []

    lines = raw_output.strip().split("\n")
    processes = []

    if not lines:
        return processes

    first_line = lines[0].strip()

    if "USER" in first_line.upper() and "PID" in first_line.upper():
        columns = first_line.split()
        if columns[0].upper() == "PID":
            return parse_busybox_format(lines)
        else:
            return parse_gnu_format(lines)
    else:
        return parse_busybox_format(lines)


def parse_gnu_format(lines: list) -> list[dict]:
    processes = []

    for line in lines[1:]:
        if not line.strip():
            continue

        parts = line.split(None, 10)
        if len(parts) < 11:
            continue

        try:
            cpu = float(parts[2])
            mem = float(parts[3])
        except ValueError:
            continue

        processes.append({
            "user": parts[0],
            "pid": parts[1],
            "cpu": cpu,
            "mem": mem,
            "command": parts[10],
        })

    return processes


def parse_busybox_format(lines: list) -> list[dict]:
    processes = []

    start_index = 1 if lines and "PID" in lines[0].upper() else 0

    total_mem_kb = 0
    try:
        with open("/proc/meminfo", "r") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    total_mem_kb = int(line.split()[1])
                    break
    except (IOError, OSError):
        pass

    uptime_seconds = 0
    try:
        with open("/proc/uptime", "r") as f:
            uptime_seconds = float(f.read().split()[0])
    except (IOError, OSError, ValueError):
        pass

    try:
        hz = os.sysconf(os.sysconf_names['SC_CLK_TCK'])
    except (AttributeError, KeyError, ValueError):
        hz = 100

    for line in lines[start_index:]:
        if not line.strip():
            continue

        parts = line.split(None, 3)
        if len(parts) < 2:
            continue

        pid = parts[0]
        user = parts[1] if len(parts) > 1 else "unknown"
        command = parts[3] if len(parts) > 3 else parts[2] if len(parts) > 2 else ""

        cpu = 0.0
        mem = 0.0

        try:
            with open(f"/proc/{pid}/status", "r") as f:
                status = f.read()

            vm_rss = 0
            for status_line in status.split("\n"):
                if status_line.startswith("VmRSS:"):
                    try:
                        vm_rss = int(status_line.split()[1])  # в KB
                    except (ValueError, IndexError):
                        vm_rss = 0
                    break

            if total_mem_kb > 0:
                mem = (vm_rss / total_mem_kb) * 100

            with open(f"/proc/{pid}/stat", "r") as f:
                stat = f.read().split()

            if len(stat) > 14:
                utime = int(stat[13])
                stime = int(stat[14])
                total_time = utime + stime

                if uptime_seconds > 0 and hz > 0:
                    cpu = (total_time / hz / uptime_seconds) * 100

        except (IOError, OSError, ValueError, IndexError):
            pass

        processes.append({
            "user": user,
            "pid": pid,
            "cpu": cpu,
            "mem": mem,
            "command": command,
        })

    return processes


def truncate_name(command: str) -> str:
    if not command:
        return "unknown"

    command = command.strip().strip("{}[]()")

    name = command.split()[0] if command else command

    return name[:MAX_NAME_LENGTH]


def build_report(processes: list[dict]) -> str:
    if not processes:
        return "Отчёт о состоянии системы:\nНе удалось получить данные о процессах."

    user_process_counts = defaultdict(int)
    for proc in processes:
        user_process_counts[proc["user"]] += 1

    users = sorted(user_process_counts.keys())

    total_mem = sum(proc["mem"] for proc in processes)
    total_cpu = sum(proc["cpu"] for proc in processes)

    top_mem_proc = max(processes, key=lambda proc: proc["mem"])
    top_cpu_proc = max(processes, key=lambda proc: proc["cpu"])

    lines = ["Отчёт о состоянии системы:", f"Пользователи системы: {', '.join(repr(user) for user in users)}",
             f"Процессов запущено: {len(processes)}", "", "Пользовательских процессов:"]
    for user in users:
        lines.append(f"{user}: {user_process_counts[user]}")
    lines.append("")
    lines.append(f"Всего памяти используется: {total_mem:.1f}%")
    lines.append(f"Всего CPU используется: {total_cpu:.1f}%")
    lines.append(
        f"Больше всего памяти использует: {truncate_name(top_mem_proc['command'])} ({top_mem_proc['mem']:.1f}%)"
    )
    lines.append(
        f"Больше всего CPU использует: {truncate_name(top_cpu_proc['command'])} ({top_cpu_proc['cpu']:.1f}%)"
    )

    return "\n".join(lines)


def save_report(report: str) -> str:
    timestamp = datetime.now().strftime("%d-%m-%Y-%H:%M")
    filename = f"{timestamp}-scan.txt"

    with open(filename, "w", encoding="utf-8") as report_file:
        report_file.write(report)

    return filename


def main() -> None:
    raw_output = get_ps_output()

    if not raw_output:
        print("не удалось получить данные ", file=sys.stderr)
        sys.exit(1)

    processes = parse_ps_output(raw_output)

    if not processes:
        print("Не удалось распарсить данные", file=sys.stderr)
        sys.exit(1)

    report = build_report(processes)

    print(report)

    filename = save_report(report)
    print(f"\nотчёт сохранён в файл: {filename}")


if __name__ == "__main__":
    main()