"""
A *very* crude WiFi captive portal setup interface.

This consists of a DNS server which responds to all 'A' queries with this device's IP
and an HTTP server which serves a very basic settings UI. When the form on that page is
submitted, the ``CONFIG.py`` file is overwritten with the new settings.
"""

import network
import socket
import select

config_file = (__file__.rpartition("/")[0] or ".") + "/CONFIG.py"
setup_portal_html_file = (__file__.rpartition("/")[0] or ".") + "/setup_portal.html"


percent_encoded_chars = ":/?#[]@!$&'()*+,;=% "


def percent_encode(value: str) -> str:
    return "".join(f"%{ord(c):02X}" if c in percent_encoded_chars else c for c in value)


def percent_decode(value: str) -> str:
    value = value.replace("+", " ")
    while True:
        i = value.find("%")
        if i >= 0:
            c = chr(int(value[i + 1 : i + 3], 16))
            value = value[:i] + c + value[i + 3 :]
        else:
            break
    return value


class HTTPServer:
    """
    Redirects all requests to ``/config?...`` where the query string contains the
    current configuration values from ``CONFIG.py``. This URL displays the contents of
    ``setup_portal.html``.

    GET requests to ``/config?`` with the ``submit=yes`` query string (along with all of
    the config options) will result in ``CONFIG.py`` being updated. (A GET request is
    used to save having to implement header parsing... I am so very lazy!)
    """

    class ClientState:
        def __init__(self, socket: socket.socket) -> None:
            self.socket = socket
            self.input_buffer = b""
            self.output_buffers: list[bytes | "TextIO"] = []

    def __init__(
        self,
        host: str,
        port: int,
        poll: select.Poll,
        max_connections: int = 3,
    ) -> None:
        self._poll = poll

        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        self._listener.bind((host, port))
        self._listener.listen(2)

        self._poll.register(self._listener)

        # fileno -> ClientState
        self._clients: dict[int, HTTPServer.ClientState] = {}

        self._max_connections = max_connections

    def poll(self, fileno: int, event: int) -> None:
        """To be called whenever Poll.poll returns with a fileno which was ready."""
        if fileno == self._listener.fileno():
            self._on_listener_event(event)
        elif fileno in self._clients:
            self._on_client_event(self._clients[fileno], event)

    def _on_listener_event(self, event: int) -> None:
        if event & select.POLLIN:
            conn, _addr = self._listener.accept()
            if len(self._clients) < self._max_connections:
                self._clients[conn.fileno()] = HTTPServer.ClientState(conn)
                self._poll.register(conn, select.POLLIN)
            else:
                conn.close()

    def _on_client_event(self, client: ClientState, event: int) -> None:
        try:
            if event & select.POLLIN:
                client.input_buffer += client.socket.recv(1024 - len(client.input_buffer))
                if b"\r\n\r\n" in client.input_buffer:
                    self._handle_request(client)
                elif len(client.input_buffer) >= 1024:
                    # HTTP request longer than 1KB, abandon
                    self._close_client(client)
            elif event & select.POLLOUT:
                if not client.output_buffers:
                    # No more data to send, close connection
                    self._close_client(client)
                elif isinstance(client.output_buffers[0], bytes):
                    # Literal bytes to send out
                    sent = client.socket.send(client.output_buffers[0])
                    if sent == len(client.output_buffers[0]):
                        del client.output_buffers[0]
                    else:
                        client.output_buffers[0] = client.output_buffers[0][sent:]
                else:
                    # File to send out
                    pos = client.output_buffers[0].tell()
                    block = client.output_buffers[0].read(1024)
                    if len(block) == 0:
                        del client.output_buffers[0]
                    else:
                        sent = client.socket.send(block)
                        client.output_buffers[0].seek(pos + sent)
            else:
                self._close_client(client)
        except OSError as exc:
            print("Client produced OSError:", exc)
            self._close_client(client)

    def _close_client(self, client: ClientState) -> None:
        try:
            fileno = client.socket.fileno()
            self._poll.unregister(fileno)
            client.socket.close()
        except OSError:
            pass
        finally:
            del self._clients[fileno]

    def _handle_request(self, client: ClientState) -> None:
        try:
            eol_index = client.input_buffer.find(b"\r")
            method_space_index = client.input_buffer.find(b" ", 0, eol_index)
            path_space_index = client.input_buffer.find(
                b" ", method_space_index + 1, eol_index
            )
            if eol_index < 0 or method_space_index < 0 or path_space_index < 0:
                client.output_buffers.append(
                    b"HTTP/1.1 400 Bad Request\r\n\r\nBad HTTP request\r\n"
                )
                return

            method = client.input_buffer[0:method_space_index].decode("utf-8")
            path = client.input_buffer[
                method_space_index + 1 : path_space_index
            ].decode("utf-8")
            print("HTTP request for:", method, path)

            if method == "GET" or method == "HEAD":
                return self._handle_get_request(client, path)
            else:
                client.output_buffers.append(
                    b"HTTP/1.1 501 Not Implemented\r\n\r\nNot implemented.\r\n"
                )
        except Exception as exc:
            client.output_buffers.append(
                b"HTTP/1.1 500 Internal Server Error\r\n\r\nError:"
            )
            client.output_buffers.append(str(exc).encode("utf-8"))
            client.output_buffers.append(b"\r\n")
        finally:
            # Start sending the response
            try:
                self._poll.modify(client.socket, select.POLLOUT)
            except Exception as exc:
                print(exc)

    def _redirect_to_config_page(
        self, client: ClientState,
        changed: bool = False,
    ) -> None:
        config_vars = {}
        try:
            exec(open(config_file).read(), {}, config_vars)
        except OSError:
            config_vars = {}

        client.output_buffers.append(
            b"HTTP/1.1 307 Temporary Redirect\r\nLocation: /config?ssid="
            + percent_encode(config_vars.get("SSID", "")).encode("utf-8")
            + b"&password="
            + percent_encode(config_vars.get("PASSWORD", "")).encode("utf-8")
            + b"&url="
            + percent_encode(config_vars.get("URL", "")).encode("utf-8")
            + (b"&changed=yes" if changed else b"")
            + b"\r\n\r\n"
        )

    def _handle_get_request(self, client: ClientState, path: str) -> None:
        # Redirect to config page
        if not path.startswith("/config?"):
            self._redirect_to_config_page(client)
            return
        else:
            _page, _qestion_mark, query_string = path.partition("?")
            query = {}
            for part in query_string.split("&"):
                key, _equals, value = part.partition("=")
                value = percent_decode(value)
                query[key] = value

            # Handle submitted form
            if (
                "ssid" in query
                and "password" in query
                and "url" in query
                and "submit" in query
            ):
                with open(config_file, "w") as f:
                    f.write(
                        f"SSID = {query['ssid']!r}\n"
                        f"PASSWORD = {query['password']!r}\n"
                        f"URL = {query['url']!r}\n"
                    )
                self._redirect_to_config_page(client, changed=True)
                return

            # General page serving case
            client.output_buffers.append(
                b"HTTP/1.1 200 OK\r\nContent-type: text/html\r\n\r\n"
            )
            client.output_buffers.append(open(setup_portal_html_file, "rb"))


class DNSServer:
    """
    A crude DNS server which will respond only to queries with a single 'A' query with a
    specified IP.
    """

    def __init__(
        self,
        host: str,
        port: int,
        poll: select.Poll,
        a_record_response_ip: str,
    ) -> None:
        self._poll = poll
        self.a_record_response_ip = a_record_response_ip

        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        self._socket.bind((host, port))
        self._poll.register(self._socket, select.POLLIN)

    def poll(self, fileno: int, event: int) -> None:
        """To be called whenever Poll.poll returns with a fileno which was ready."""
        if fileno == self._socket.fileno():
            data, addr = self._socket.recvfrom(4096)

            try:
                request_id = data[0:2]

                # Ignore non-queries (qr=1 -> response)
                qr = bool(data[1 * 2] & 0x80)
                assert qr == 0, "Query required"

                # Ignore anything other than a standard query
                opcode = (data[1 * 2] >> 3) & 0x0F
                assert opcode == 0, "Standard queries required"

                # Recursion desired bit (to be copied into response)
                rd = bool(data[1 * 2] & 0x01)

                qd_count = (data[(2 * 2) + 0] << 8) | data[(2 * 2) + 1]
                an_count = (data[(3 * 2) + 0] << 8) | data[(3 * 2) + 1]
                ns_count = (data[(4 * 2) + 0] << 8) | data[(4 * 2) + 1]
                ar_count = (data[(5 * 2) + 0] << 8) | data[(5 * 2) + 1]

                # Expecting exactly one question
                assert qd_count == 1, "Single query required"
                assert an_count == 0, "No answers expected"
                assert ns_count == 0, "No name server resource records expected"
                assert ar_count == 0, "No additional records expected"

                # Read (but ignore) the QNAME
                i = 6 * 2
                qname_start = i
                parts = []
                while data[i] != 0:
                    parts.append(data[i + 1 : i + 1 + data[i]].decode("utf-8"))
                    i += 1 + data[i]
                print("DNS A query for:", ".".join(parts))
                i += 1  # Skip 0 octet at end
                qname_end = i

                # Expecting A record query
                qtype = (data[i] << 8) | data[i + 1]
                i += 2
                assert (
                    qtype == 1 or qtype == 255
                ), "Only A or all record queries supported"

                # Expecting IN (internet) query
                qclass = (data[i] << 8) | data[i + 1]
                i += 2
                assert (
                    qclass == 1 or qclass == 255
                ), "Only IN or all class queries supported"

                # End of message (hopefully)
                assert i == len(data), "Unexpected extra data in message"

                # Lets bodge together a reply
                response = request_id

                response += bytes(
                    [
                        (
                            (1 << 7)  # QR = 1 (response)
                            | int(rd)  # RD (same as original request)
                        ),
                        ((1 << 7)),  # RA = 1 (lets claim we support recursion)
                    ],
                )

                # Returning original question and single answer
                #             QD    AN    NS  AR   count
                response += b"\0\x01\0\x01\0\0\0\0"

                # Original query
                response += data[6 * 2 :]

                # Resource record
                response += data[qname_start:qname_end]
                response += b"\0\x01"  # TYPE = 1 (A record)
                response += b"\0\x01"  # CLASS = 1 (internet)
                response += b"\0\0\x01\x2c"  # TTL = 5*60 seconds
                response += b"\0\x04"  # RDLENGTH = 4 (for 32 bit IPv4 address)
                response += bytes(map(int, self.a_record_response_ip.split(".")))

                self._socket.sendto(response, addr)

            except Exception as exc:
                print(exc)
                self._send_format_error(data, addr)

    def _send_format_error(self, data: bytes, addr: str) -> None:
        request_id = data[0:2]
        rd = bool(data[1 * 2] & 0x01)
        opcode = (data[1 * 2] >> 3) & 0x0F

        response = request_id  # Same as original request
        response += bytes(
            [
                (
                    (1 << 7)  # QR = 1 (response)
                    | (opcode << 3)  # OPCODE (same as original request)
                    | int(rd)  # RD (same as original request)
                ),
                (
                    (1 << 7)  # RA = 1 (lets claim we support recursion)
                    | 1  # RCODE = 1 (Format error)
                ),
            ]
        )
        response += b"\0\0\0\0\0\0\0\0"  # qd, an, ns, ar count = 0

        self._socket.sendto(response, addr)


def main_loop(ip_addr: str):
    """Serve the setup portal forever."""
    poll = select.poll()
    http = HTTPServer("0.0.0.0", 80, poll)
    dns = DNSServer("0.0.0.0", 53, poll, ip_addr)

    while True:
        for obj_event in poll.poll(1_000):
            obj = obj_event[0]
            event = obj_event[1]
            http.poll(obj.fileno(), event)
            dns.poll(obj.fileno(), event)
