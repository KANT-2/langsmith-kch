"""Read-only deployment preflight. This does not prove hosted workflow acceptance."""
import argparse
import json
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def origin(value, allow_local=False):
    p = urlsplit(value)
    if (
        not p.hostname or p.username or p.password or p.query or p.fragment
        or p.path not in ("", "/")
        or not (p.scheme == "https" or (
            allow_local and p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost", "::1")
        ))
    ):
        raise argparse.ArgumentTypeError("Use an HTTPS origin (HTTP only on loopback with --local).")
    return value.rstrip("/")


def get(url, timeout):
    request = Request(url, headers={"Accept": "application/json"})
    try:
        response = build_opener(NoRedirect).open(request, timeout=timeout)
    except HTTPError as error:
        response = error
    with response:
        kind = response.headers.get_content_type()
        if kind != "application/json":
            return response.code, None
        try:
            data = json.loads(response.read(65536))
        except (UnicodeError, ValueError):
            data = None
        return response.code, data


def run(api, web, timeout, fetch=get):
    checks = {}
    report = {"checks": checks, "service_mode": "unknown"}
    for name, endpoint, valid in (
        ("render_health", api + "/health", lambda s, d: s == 200 and isinstance(d, dict)
         and d.get("status") == "ok" and isinstance(d.get("openai_configured"), bool)
         and isinstance(d.get("langsmith_tracing"), bool)),
        ("render_session_contract", api + "/api/passes", lambda s, d: s == 401 and isinstance(d, dict)
         and isinstance(d.get("detail"), str) and "POST /api/session" in d["detail"]),
        ("vercel_api_rewrite", web + "/api/passes", lambda s, d: s == 401 and isinstance(d, dict)
         and isinstance(d.get("detail"), str) and "POST /api/session" in d["detail"]),
    ):
        try:
            status, body = fetch(endpoint, timeout)
            checks[name] = {"passed": valid(status, body), "status": status}
            if name == "render_health" and checks[name]["passed"]:
                report["service_mode"] = "provider_key_configured" if body["openai_configured"] else "no_provider_key"
                report["langsmith_tracing_configured"] = body["langsmith_tracing"]
        except (OSError, TimeoutError):
            checks[name] = {"passed": False, "status": None}
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--api", required=True, help="Render origin")
    p.add_argument("--web", required=True, help="Vercel origin")
    p.add_argument("--local", action="store_true", help="Allow HTTP only on loopback test servers")
    p.add_argument("--timeout", default=90, type=float)
    args = p.parse_args()
    try:
        api, web = origin(args.api, args.local), origin(args.web, args.local)
        if not 0 < args.timeout <= 120:
            p.error("--timeout must be positive and at most 120 seconds")
    except (argparse.ArgumentTypeError, ValueError) as error:
        p.error(str(error))
    report = run(api, web, args.timeout)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all(item["passed"] for item in report["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
