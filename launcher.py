from app.config_manager import load_api_config


def main() -> None:
    import sys
    if sys.argv[1:2] == ["--web"]:
        sys.argv.pop(1)
        import web_start
        return web_start.main()
    from desktop_app.main_window import run_desktop_app
    if sys.argv[1:] == ["--check-ui"]:
        from desktop_app.selfcheck import run
        raise SystemExit(run())
    # 确保根目录 api.json 就绪，直接启动纯原生桌面软件（非浏览器/非网页）
    load_api_config()
    run_desktop_app()


if __name__ == "__main__":
    main()
