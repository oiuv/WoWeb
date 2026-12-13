import argparse
import logging
import os
from pathlib import Path

from woweb.app import application


def load_environment(path):
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value)


def main():
    load_environment(Path(__file__).resolve().with_name(".env"))
    parser = argparse.ArgumentParser(description="GameIvy 魔兽世界社区站")
    parser.add_argument("--host", default=os.getenv("WOWEB_LISTEN_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("WOWEB_PORT", "8765")))
    parser.add_argument("--preview", action="store_true", help="使用本机预览服务器")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.preview:
        from socketserver import ThreadingMixIn
        from wsgiref.simple_server import WSGIServer, make_server

        class PreviewServer(ThreadingMixIn, WSGIServer):
            daemon_threads = True

        if args.host != "127.0.0.1":
            parser.error("预览仅支持绑定 127.0.0.1。")
        current = os.getenv("WOWEB_ORIGINS", "")
        os.environ["WOWEB_ORIGINS"] = f"{current},http://127.0.0.1:{args.port},http://localhost:{args.port}"
        with make_server(args.host, args.port, application, server_class=PreviewServer) as server:
            print(f"http://{args.host}:{args.port}", flush=True)
            server.serve_forever()
    else:
        from waitress import serve

        options = {}
        if proxy := os.getenv("WOWEB_TRUSTED_PROXY"):
            options.update(trusted_proxy=proxy, trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"})
        serve(application, host=args.host, port=args.port, threads=8, max_request_body_size=6 * 1024 * 1024, **options)


if __name__ == "__main__":
    main()
