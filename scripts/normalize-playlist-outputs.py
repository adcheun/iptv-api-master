from pathlib import Path
import os
import re
import shutil


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config"
OUTPUT = ROOT / "output"
IPV6_LITERAL_URL = re.compile(r"://\[[0-9a-fA-F:]+\]")
M3U_TVG_URL = re.compile(r'x-tvg-url="[^"]*"')
BLOCKED_EXT_RE = re.compile(r"\.(?:swf|ctv|flv)(?:$|[?#])", re.IGNORECASE)
FALLBACK_BLOCKED_KEYWORDS = (
    "cdn.qd.je",
    "163189.xyz",
    "cdn6.cc.cd",
    "168.sryze.cc",
    "123.rr.kg",
    "hidns.vip",
    "jdshipin.com",
    "mag.trexlive.me",
    "live.264788.xyz",
    "jiduo.me",
    "catvod.com",
    "122.152.202.33",
    "home.chenpingfeng.com",
    "www.frankgb.cn",
    "104.152.209.49",
    "63.141.230.178",
    "107.150.60.122",
    "freetv.fun",
)


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def write_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def load_blocked_keywords() -> tuple[str, ...]:
    keywords: list[str] = list(FALLBACK_BLOCKED_KEYWORDS)
    for line in read_lines(CONFIG / "blacklist.txt"):
        item = line.strip()
        if item and not item.startswith("#") and item not in keywords:
            keywords.append(item)
    return tuple(keywords)


def is_blocked_url(url: str, blocked_keywords: tuple[str, ...]) -> bool:
    u = url.strip()
    if not u or u == "url" or "198.18.0.0" in u:
        return True
    if BLOCKED_EXT_RE.search(u):
        return True
    return any(kw in u for kw in blocked_keywords)


def remove_ipv6_literal_txt(path: Path) -> None:
    lines = read_lines(path)
    if lines:
        write_lines(path, [line for line in lines if not IPV6_LITERAL_URL.search(line)])


def remove_ipv6_literal_m3u(path: Path) -> None:
    lines = read_lines(path)
    if not lines:
        return
    cleaned: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.startswith("#EXTINF"):
            if not IPV6_LITERAL_URL.search(line):
                cleaned.append(line)
            index += 1
            continue
        block = [line]
        index += 1
        while index < len(lines) and lines[index].startswith("#EXTVLCOPT:"):
            block.append(lines[index])
            index += 1
        if index >= len(lines):
            cleaned.extend(block)
            break
        url_line = lines[index]
        index += 1
        if not IPV6_LITERAL_URL.search(url_line):
            cleaned.extend(block)
            cleaned.append(url_line)
    write_lines(path, cleaned)


def strip_extvlcopt_m3u(path: Path) -> None:
    lines = read_lines(path)
    if not lines:
        return
    write_lines(path, [line for line in lines if not line.startswith("#EXTVLCOPT:")])


def clean_txt_playlist(path: Path, blocked_keywords: tuple[str, ...]) -> None:
    lines = read_lines(path)
    if not lines:
        return

    first_valid_url = ""
    current_group = ""
    filtered_entries: list[tuple[str, str, str]] = []
    seen_per_group_channel: set[tuple[str, str, str]] = set()

    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            filtered_entries.append(("blank", "", ""))
            continue
        if stripped.endswith(",#genre#"):
            current_group = stripped
            filtered_entries.append(("genre", stripped, ""))
            continue
        if "," not in stripped:
            continue
        name, url = stripped.split(",", 1)
        url_clean = url.strip()
        is_update_banner = "更新时间" in current_group
        if not is_update_banner:
            if is_blocked_url(url_clean, blocked_keywords):
                continue
            key = (current_group, name.strip(), url_clean)
            if key in seen_per_group_channel:
                continue
            seen_per_group_channel.add(key)
            if not first_valid_url:
                first_valid_url = url_clean
            filtered_entries.append(("channel", name.strip(), url_clean))
        else:
            filtered_entries.append(("banner", name.strip(), url_clean))

    out_lines: list[str] = []
    for kind, a, b in filtered_entries:
        if kind == "blank":
            if out_lines and out_lines[-1] != "":
                out_lines.append("")
        elif kind == "genre":
            out_lines.append(a)
        elif kind == "banner":
            banner_url = b if not is_blocked_url(b, blocked_keywords) else first_valid_url
            if banner_url:
                out_lines.append(f"{a},{banner_url}")
        elif kind == "channel":
            out_lines.append(f"{a},{b}")

    write_lines(path, out_lines)


def clean_m3u_playlist(path: Path, blocked_keywords: tuple[str, ...]) -> None:
    lines = read_lines(path)
    if not lines:
        return

    header = lines[0] if lines[0].startswith("#EXTM3U") else "#EXTM3U"
    items: list[tuple[str, str]] = []
    first_valid_url = ""
    seen_per_channel: set[tuple[str, str, str]] = set()

    index = 1 if lines[0].startswith("#EXTM3U") else 0
    while index < len(lines):
        line = lines[index].strip()
        if not line.startswith("#EXTINF"):
            index += 1
            continue
        extinf = line
        index += 1
        while index < len(lines) and lines[index].strip().startswith("#"):
            index += 1
        if index >= len(lines):
            break
        url_line = lines[index].strip()
        index += 1

        is_update_banner = 'group-title="🕘️更新时间"' in extinf or "更新时间" in extinf
        if is_update_banner:
            items.append((extinf, url_line))
            continue
        if is_blocked_url(url_line, blocked_keywords):
            continue

        group_match = re.search(r'group-title="([^"]*)"', extinf)
        group_name = group_match.group(1) if group_match else ""
        channel_name = extinf.rsplit(",", 1)[-1].strip()
        dedup_key = (group_name, channel_name, url_line)
        if dedup_key in seen_per_channel:
            continue
        seen_per_channel.add(dedup_key)
        if not first_valid_url:
            first_valid_url = url_line
        items.append((extinf, url_line))

    cleaned: list[str] = [header]
    for extinf, url_line in items:
        is_update_banner = 'group-title="🕘️更新时间"' in extinf or "更新时间" in extinf
        if is_update_banner:
            final_url = url_line if not is_blocked_url(url_line, blocked_keywords) else first_valid_url
            if final_url:
                cleaned.append(extinf)
                cleaned.append(final_url)
        else:
            cleaned.append(extinf)
            cleaned.append(url_line)

    write_lines(path, cleaned)


def copy_file(source: Path, destination: Path) -> None:
    if not source.exists():
        raise FileNotFoundError(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def rewrite_public_epg_url(path: Path) -> None:
    repository = os.getenv("GITHUB_REPOSITORY")
    lines = read_lines(path)
    if not repository or not lines or not lines[0].startswith("#EXTM3U"):
        return
    value = f'x-tvg-url="https://raw.githubusercontent.com/{repository}/main/output/epg/epg.gz"'
    lines[0] = M3U_TVG_URL.sub(value, lines[0]) if M3U_TVG_URL.search(lines[0]) else f"{lines[0]} {value}"
    write_lines(path, lines)


def main() -> None:
    blocked_keywords = load_blocked_keywords()
    default_txt = OUTPUT / "my_iptv.txt"
    default_m3u = OUTPUT / "my_iptv.m3u"
    ipv4_txt = OUTPUT / "my_iptv_ipv4.txt"
    ipv4_m3u = OUTPUT / "my_iptv_ipv4.m3u"
    ipv6_txt = OUTPUT / "my_iptv_ipv6_hd.txt"
    ipv6_m3u = OUTPUT / "my_iptv_ipv6_hd.m3u"

    remove_ipv6_literal_txt(ipv4_txt)
    remove_ipv6_literal_m3u(ipv4_m3u)

    for path in (default_txt, ipv4_txt, ipv6_txt):
        clean_txt_playlist(path, blocked_keywords)

    for path in (default_m3u, ipv4_m3u, ipv6_m3u):
        rewrite_public_epg_url(path)
        strip_extvlcopt_m3u(path)
        clean_m3u_playlist(path, blocked_keywords)

    copy_file(default_txt, OUTPUT / "result.txt")
    copy_file(default_m3u, OUTPUT / "result.m3u")
    copy_file(ipv4_txt, OUTPUT / "ipv4/result.txt")
    copy_file(ipv4_m3u, OUTPUT / "ipv4/result.m3u")
    copy_file(ipv6_txt, OUTPUT / "ipv6/result.txt")
    copy_file(ipv6_m3u, OUTPUT / "ipv6/result.m3u")


if __name__ == "__main__":
    main()
