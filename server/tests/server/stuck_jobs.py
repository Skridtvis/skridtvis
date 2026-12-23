"""Jobs for a worker that never gets ready."""
import time


def warm_up():
    time.sleep(600)


JOBS = {}
