import os
import subprocess
import sys
import time

from server.jobs import Refusal


def warm_up():
    pass


def echo(**a):
    return a


def pid():
    return os.getpid()


def sleep(seconds):
    time.sleep(seconds)


def burn(seconds):
    t = time.process_time()
    while time.process_time() - t < seconds:
        pass


def child():
    subprocess.run(["sleep", "61.7"])


def crash():
    os._exit(11)


def eat(mb):
    keep = []
    for _ in range(mb // 50):
        keep.append(os.urandom(50 << 20))
        time.sleep(0.05)


KEPT = []


def grow(mb):
    KEPT.append(os.urandom(mb << 20))


def hungry_child(mb, seconds=20):
    subprocess.run([sys.executable, "-c", f"import os, time; x = os.urandom({mb} << 20); time.sleep({seconds})"])


def refuse():
    raise Refusal("not like this")


def fault():
    raise RuntimeError("secret detail")


def noisy():
    print("hello")
    sys.stdout.flush()
    subprocess.run(["echo", "hello from a child"])
    return "ok"


JOBS = {f.__name__: f for f in (echo, pid, sleep, burn, child, crash, eat, grow, hungry_child, refuse, fault, noisy)}
