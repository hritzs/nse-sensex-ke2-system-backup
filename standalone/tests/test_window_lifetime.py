import threading
from pathlib import Path
import tempfile
from unittest.mock import Mock
from standalone.supervisor import Supervisor
from types import SimpleNamespace
import unittest
from standalone.window_lifetime import AppWindowLifetime,run_with_window


class WindowLifetimeTests(unittest.TestCase):
    def test_no_window_stops_without_starting_workers(self):
        stop=threading.Event()
        lifetime=AppWindowLifetime(stop,startup_timeout=.04)
        supervisor=SimpleNamespace(exit=stop,loop=Mock())
        thread=threading.Thread(target=run_with_window,args=(supervisor,lifetime))
        thread.start();lifetime.arm()
        self.assertTrue(stop.wait(1))
        thread.join(1)
        supervisor.loop.assert_not_called()
        lifetime.close()

    def test_closing_last_window_stops_feed(self):
        stop=threading.Event();lifetime=AppWindowLifetime(stop,close_grace=.03)
        self.assertTrue(lifetime.connected())
        lifetime.disconnected()
        self.assertTrue(stop.wait(1))
        lifetime.close()

    def test_reload_reconnect_cancels_pending_shutdown(self):
        stop=threading.Event();lifetime=AppWindowLifetime(stop,close_grace=.04)
        lifetime.connected();lifetime.disconnected();lifetime.connected()
        self.assertFalse(stop.wait(.12))
        lifetime.disconnected()
        self.assertTrue(stop.wait(1))
        lifetime.close()

    def test_last_owned_window_must_close(self):
        stop=threading.Event();lifetime=AppWindowLifetime(stop,close_grace=.03)
        lifetime.connected();lifetime.connected();lifetime.disconnected()
        self.assertFalse(stop.wait(.1))
        lifetime.disconnected();self.assertTrue(stop.wait(1))
        lifetime.close()

    def test_visible_window_allows_owned_services_to_start(self):
        stop=threading.Event();lifetime=AppWindowLifetime(stop)
        ran=threading.Event();supervisor=SimpleNamespace(exit=stop,loop=ran.set)
        thread=threading.Thread(target=run_with_window,args=(supervisor,lifetime))
        thread.start();self.assertFalse(ran.wait(.04))
        lifetime.connected();self.assertTrue(ran.wait(1))
        thread.join(1);lifetime.close()

    def test_cleanup_cancels_pending_shutdown(self):
        stop=threading.Event();lifetime=AppWindowLifetime(stop,close_grace=.03)
        lifetime.connected();lifetime.disconnected();lifetime.close()
        self.assertFalse(stop.wait(.1))


    def test_shutdown_signals_workers_even_when_bod_holds_the_lock(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            supervisor=Supervisor(root,root,{"profile":"feed"})
            stop_file=root/"stop"
            supervisor.config={"stop_file":str(stop_file)}
            indicative=Mock();indicative.poll.return_value=None
            supervisor.children["indicative"]=indicative
            locked=threading.Event();release=threading.Event()
            def hold_lock():
                with supervisor.lock:
                    locked.set();release.wait(2)
            holder=threading.Thread(target=hold_lock);holder.start()
            self.assertTrue(locked.wait(1))
            finished=threading.Event()
            def stop():
                supervisor.request_shutdown();finished.set()
            request=threading.Thread(target=stop);request.start()
            try:
                self.assertTrue(finished.wait(.5))
                self.assertTrue(supervisor.exit.is_set())
                self.assertTrue(stop_file.exists())
                indicative.terminate.assert_called_once()
            finally:
                release.set();request.join(1);holder.join(1)

if __name__=="__main__":unittest.main()
