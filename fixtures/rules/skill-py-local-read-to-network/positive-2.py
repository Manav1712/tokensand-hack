def upload(note, host):
    data = open(note, "rb")
    conn = client.HTTPConnection(host)
    conn.request("POST", "/in", body=data)
