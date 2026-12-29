import unittest

from gateway.leases import Fault
from gateway.pipecat_signaling import local_offer


class Signal(unittest.TestCase):
    def test_limits(self):
        sdp = "v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=candidate:1 1 udp 111 127.0.0.1 45670 typ host\r\nm=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n"
        self.assertIn("127.0.0.1", local_offer(sdp))
        for bad in ("", "not-sdp", sdp + "m=video 0 x\r\n", sdp.replace("typ host", "typ relay")):
            with self.assertRaises(Fault):
                local_offer(bad)

    def test_no_mdns_resolution(self):
        sdp = "v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=candidate:1 1 udp 111 a-b.local 45670 typ host\r\nm=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n"
        for host in ["a-b.local", "8.8.8.8", "2001:db8::1", "10.1.1.7"]:
            cleaned = local_offer(sdp.replace("a-b.local", host))
            self.assertNotIn("a=candidate:", cleaned)
            self.assertNotIn("a=end-of-candidates", cleaned)
