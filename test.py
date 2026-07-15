import threading

import threading
import time

def worker():
    print(threading.current_thread())
    for i in range(5):
        print(f"子线程：{i}")
        time.sleep(1)

print("创建线程")

t = threading.Thread(target=worker)

print("启动线程")

t.start()

print("主线程继续")
