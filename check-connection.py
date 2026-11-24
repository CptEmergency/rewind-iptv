#!/usr/bin/env python3
"""Local provider diagnostics. Reports server addresses, never account URLs."""

import argparse
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener, getproxies, HTTPRedirectHandler

AGENT = "VLC/3.0.20 LibVLC/3.0.20"
LIMIT = 65536


def body_type(data):
    data = data.lstrip(b"\xef\xbb\xbf \r\n\t")
    if b"#EXTINF:" in data:
        return "M3U channel list"
    if data.startswith(b"#EXTM3U"):
        return "HLS stream or M3U header"
    if data[:20].lower().startswith((b"<!doctype html", b"<html")):
        return "HTML page"
    if data.startswith((b"{", b"[")):
        return "JSON"
    if data.startswith(b"\x1f\x8b"):
        return "gzip data"
    return "other" if data else "empty or not downloaded"


def body_summary(data):
    result = {"body_type": body_type(data)}
    try:
        payload = json.loads(data)
        info = payload.get("user_info") if isinstance(payload, dict) else None
        if isinstance(info, dict) and "auth" in info:
            result["account_authenticated"] = info["auth"] in (1, "1", True)
    except (ValueError, UnicodeDecodeError):
        pass
    lower = data.lower()
    # Only emit these fixed labels, never arbitrary provider body text.
    hints = [word for word in ("captcha", "cloudflare", "access denied", "invalid credentials", "expired", "forbidden")
             if word.encode() in lower]
    if hints:
        result["response_hints"] = hints
    return result


def target_summary(url, original):
    parts = urlsplit(url)
    original_parts = urlsplit(original)
    original_query = dict(parse_qsl(original_parts.query, keep_blank_values=True))
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    host = parts.hostname or ""
    # A provider may embed an account value in a redirect's subdomain. Redact
    # all original query values and URL userinfo before reporting the hostname.
    secrets = [value for value in original_query.values() if value]
    secrets += [value for value in (original_parts.username, original_parts.password) if value]
    for secret in sorted(set(secrets), key=len, reverse=True):
        host = re.sub(re.escape(secret), "<redacted>", host, flags=re.IGNORECASE)
    endpoint = parts.path.rsplit("/", 1)[-1]
    matches = {field: query.get(field) == original_query[field]
               for field in ("username", "password") if field in original_query}
    return {"scheme": parts.scheme, "host": host,
            "port": parts.port or (443 if parts.scheme == "https" else 80),
            "endpoint": endpoint if endpoint in {"player_api.php", "get.php", "xmltv.php"} else "other",
            "same_host_as_original": parts.hostname == original_parts.hostname,
            "login_parameters_unchanged": matches}


def curl_redirects(headers, original):
    redirects, current = [], original
    for block in re.split(r"\r?\n\r?\n", headers):
        status = re.match(r"HTTP/\S+\s+(\d{3})", block)
        location = re.search(r"^location:\s*(.+)$", block, re.IGNORECASE | re.MULTILINE)
        if status and location and 300 <= int(status[1]) < 400:
            target = urljoin(current, location[1].strip())
            redirects.append({"status": int(status[1]), "target": target_summary(target, original)})
            current = target
    return redirects


def python_probe(url):
    redirects = []
    targets = []
    class Redirects(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            redirects.append(int(code))
            targets.append({"status": int(code), "target": target_summary(urljoin(req.full_url, newurl), url)})
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    request = Request(url, headers={"User-Agent": AGENT, "Accept": "*/*"})
    try:
        try:
            response = build_opener(Redirects(), HTTPCookieProcessor(CookieJar())).open(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            return {"status": response.code, "redirects": redirects, "redirect_targets": targets,
                    "final_server": target_summary(response.geturl(), url),
                    **body_summary(response.read(LIMIT))}
    except Exception as error:
        # Exception messages can include credentials. Only emit the class.
        return {"status": None, "error_type": type(error).__name__, "redirects": redirects, "redirect_targets": targets}


def curl_probe(url):
    executable = shutil.which("curl")
    if not executable:
        return {"available": False}
    with tempfile.TemporaryDirectory(prefix="rewind-check-") as directory:
        root = Path(directory)
        header, body = root / "headers", root / "body"
        cookies = root / "cookies"
        escaped = url.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "\\r").replace("\n", "\\n")
        command = [executable, "--disable", "--silent", "--location", "--max-redirs", "5",
                   "--connect-timeout", "10", "--max-time", "30", "--max-filesize", str(LIMIT),
                   "--proto", "=http,https", "--proto-redir", "=http,https",
                   "--user-agent", AGENT, "--header", "Accept: */*", "--dump-header", str(header),
                   "--output", str(body), "--cookie-jar", str(cookies), "--cookie", str(cookies),
                   "--write-out", "%{http_code}\n%{url_effective}", "--config", "-"]
        try:
            # The URL is sent on stdin, rather than exposing it in process args.
            result = subprocess.run(command, input='url = "' + escaped + '"\n',
                                    capture_output=True, text=True, timeout=35)
            headers = header.read_text(errors="replace") if header.exists() else ""
            codes = re.findall(r"^HTTP/\S+\s+(\d{3})", headers, re.MULTILINE)
            status, _, final_url = result.stdout.partition("\n")
            return {"status": int(status) if re.fullmatch(r"\d{3}", status) else None,
                    "response_codes": [int(code) for code in codes], "curl_exit_code": result.returncode,
                    "redirect_targets": curl_redirects(headers, url),
                    "final_server": target_summary(final_url, url) if final_url else None,
                    **body_summary(body.read_bytes()[:LIMIT] if body.exists() else b""),
                    "diagnostic_size_limit_reached": result.returncode == 63}
        except Exception as error:
            return {"status": None, "error_type": type(error).__name__}


def diagnose(url):
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or any(c in url for c in "\r\n\x00"):
        raise ValueError("Enter the complete HTTP or HTTPS playlist URL.")
    return {"report_version": 3, "user_agent_profile": "Lume catalog", "proxy_environment_present":
            bool(set(getproxies()) & {"http", "https", "all"}), "python": python_probe(url), "curl": curl_probe(url)}


def xtream_url(server, username, password):
    parts = urlsplit(server.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("Use the complete HTTP or HTTPS server address from Lume.")
    path = parts.path.rstrip("/")
    if path.rsplit("/", 1)[-1].lower() in {"get.php", "player_api.php", "xmltv.php"}:
        path = path.rsplit("/", 1)[0]
    params = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
              if key.lower() not in {"username", "password", "action", "type", "output"}]
    params += [("username", username), ("password", password)]
    return urlunsplit((parts.scheme, parts.netloc, path + "/player_api.php", urlencode(params, quote_via=quote), ""))


def main():
    parser = argparse.ArgumentParser(description="Compare provider requests without printing credentials")
    parser.add_argument("--xtream", action="store_true", help="Check account login using the server, username and password from Lume")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        print("Run this check in a terminal so your details can be entered without echoing them.")
        return 2
    print("This makes two small requests to your provider. Input is hidden and details are not retained.")
    try:
        if args.xtream:
            print("Use the exact account details that work in Lume. Nothing appears while you type or paste.")
            server = getpass.getpass("Server address: ").strip()
            username = getpass.getpass("Username: ")
            password = getpass.getpass("Password: ")
            url = xtream_url(server, username, password)
        else:
            url = getpass.getpass("M3U URL: ").strip()
        report = diagnose(url)
        report["request_type"] = "Xtream account login" if args.xtream else "M3U download"
        if args.xtream:
            report["input_checks"] = {"username_has_outer_whitespace": username != username.strip(),
                                      "password_has_outer_whitespace": password != password.strip()}
    except (ValueError, KeyboardInterrupt, EOFError):
        print("Check cancelled or URL invalid. No link has been printed.")
        return 2
    print(json.dumps(report, indent=2))
    print("The report shows server names and ports, but no full URL, credentials or response body. Share only this JSON report.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
