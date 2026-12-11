// Window ownership is automatic; this is not an account/login mechanism.
(() => {
  const token = new URLSearchParams(location.hash.slice(1)).get('ke2-window');
  if (!token) return; // An ordinary status tab does not own the desktop app.
  let socket = null, leaving = false, retry = null;
  function connect() {
    if (leaving) return;
    socket = new WebSocket('ws://' + location.host + '/api/window?token=' + encodeURIComponent(token));
    socket.onclose = () => { if (!leaving) retry = setTimeout(connect, 250); };
    socket.onerror = () => { socket.close(); };
  }
  addEventListener('pagehide', () => {
    leaving = true;
    clearTimeout(retry);
    if (socket) socket.close(1000, 'App window closed');
  });
  connect();
})();
