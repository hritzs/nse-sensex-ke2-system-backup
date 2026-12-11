"""Stop owned services when the interactive app window goes away."""
import threading
import uuid

class AppWindowLifetime:
    def __init__(self, stop, startup_timeout=45, close_grace=2):
        self.token=uuid.uuid4().hex
        self.ready=threading.Event()
        self.stop=stop
        self.startup_timeout=startup_timeout
        self.close_grace=close_grace
        self._lock=threading.Lock()
        self._connections=0
        self._generation=0
        self._timers=[]
        self._closed=False

    def _schedule(self,seconds,callback):
        timer=threading.Timer(seconds,callback)
        timer.daemon=True
        self._timers.append(timer)
        timer.start()

    def arm(self):
        def expired():
            with self._lock:
                if not self._closed and not self.ready.is_set():
                    self.stop.set()
        with self._lock:
            self._schedule(self.startup_timeout,expired)

    def connected(self):
        with self._lock:
            if self._closed or self.stop.is_set():return False
            self._connections+=1
            self._generation+=1
            self.ready.set()
            return True

    def disconnected(self):
        with self._lock:
            if self._closed:return
            self._connections=max(0,self._connections-1)
            self._generation+=1
            generation=self._generation
            if self._connections:return
            def expired():
                with self._lock:
                    if (not self._closed and self._generation==generation
                            and self._connections==0):
                        self.stop.set()
            self._schedule(self.close_grace,expired)

    def close(self):
        with self._lock:
            self._closed=True
            for timer in self._timers:timer.cancel()
            self._timers.clear()

def run_with_window(supervisor,lifetime):
    """No owned workers start until the interactive page is present."""
    if lifetime is not None:
        while not supervisor.exit.is_set():
            if lifetime.ready.wait(.1):break
    if not supervisor.exit.is_set():
        supervisor.loop()
