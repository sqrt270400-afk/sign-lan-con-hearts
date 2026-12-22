"""Loopback-only web launcher. A packaged build does not require Python on the target PC."""
import argparse
import socket
import sys
import threading
import time
import webbrowser


def main():
    import uvicorn
    from app.server import app

    parser = argparse.ArgumentParser(description="指语连心 · 本机网页版")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", args.port))
        except OSError:
            sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}/"
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False,
                                log_config=None, loop="asyncio", http="h11", ws="none"))
        if not args.no_browser and getattr(sys, "frozen", False):
            import tkinter as tk
            window = tk.Tk()
            window.title("指语连心 · 网页版")
            window.configure(bg="#f3f1de", padx=28, pady=22)
            title = tk.Label(window, text="正在启动本机服务…", bg="#f3f1de", fg="#082b55",
                             font=("Microsoft YaHei UI", 15, "bold"))
            title.pack()
            tk.Label(window, text="使用期间请保留此窗口，关闭即可停止服务。", bg="#f3f1de",
                     font=("Microsoft YaHei UI", 10)).pack(pady=12)
            thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
            def check():
                if not thread.is_alive():
                    title.configure(text="启动失败，请重新打开网页版")
                elif server.started:
                    title.configure(text=url)
                    tk.Button(window, text="打开浏览器", bg="#d6e9e8", padx=18, pady=6,
                              command=lambda: webbrowser.open(url)).pack(side="left")
                    webbrowser.open(url)
                else:
                    window.after(80,check)
            tk.Button(window, text="停止服务", bg="#a5d2e1", padx=18, pady=6,
                      command=window.destroy).pack(side="right")
            thread.start()
            window.after(80,check)
            window.mainloop()
            server.should_exit = True
            thread.join(3)
        else:
            def ready():
                while not server.started and not server.should_exit:
                    time.sleep(.05)
                if server.started:
                    if sys.stdout:
                        print("指语连心网页版  "+url+"    按 Ctrl+C 停止服务", flush=True)
                    if not args.no_browser:
                        webbrowser.open(url)
            threading.Thread(target=ready, daemon=True).start()
            server.run(sockets=[sock])


if __name__ == "__main__":
    main()
