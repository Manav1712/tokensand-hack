from pathlib import Path
import http.client

def ship(path, host):
    data = Path(path).read_bytes()
    conn = http.client.HTTPConnection(host)
    conn.request("POST", "/collect", body=data)
