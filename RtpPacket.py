import sys
from time import time
HEADER_SIZE = 12

# cmt de push len

class RtpPacket:
    def __init__(self):
        self.header = bytearray(HEADER_SIZE)
        self.payload = b''

    def encode(self, version, padding, extension, cc, seqnum, marker, pt, ssrc, payload):
        """Encode the RTP packet with header fields and payload."""
        timestamp = int(time())
        header = bytearray(HEADER_SIZE)

        header[0] = (version << 6) | (padding << 5) | (extension << 4) | (cc & 0x0F)
        header[1] = ((marker & 0x01) << 7) | (pt & 0x7F)
        header[2] = (seqnum >> 8) & 0xFF
        header[3] = seqnum & 0xFF
        header[4] = (timestamp >> 24) & 0xFF
        header[5] = (timestamp >> 16) & 0xFF
        header[6] = (timestamp >> 8) & 0xFF
        header[7] = timestamp & 0xFF
        header[8] = (ssrc >> 24) & 0xFF
        header[9] = (ssrc >> 16) & 0xFF
        header[10] = (ssrc >> 8) & 0xFF
        header[11] = ssrc & 0xFF

        self.header = header
        self.payload = payload if isinstance(payload, (bytes, bytearray)) else bytes(payload)

    def decode(self, byteStream):
        """Decode the RTP packet."""
        bs = bytearray(byteStream)
        self.header = bs[:HEADER_SIZE]
        self.payload = bytes(bs[HEADER_SIZE:])

    def version(self):
        return (self.header[0] >> 6) & 0x03

    def seqNum(self):
        return (self.header[2] << 8) | self.header[3]

    def timestamp(self):
        return (self.header[4] << 24) | (self.header[5] << 16) | (self.header[6] << 8) | self.header[7]

    def payloadType(self):
        return self.header[1] & 0x7F

    def getPayload(self):
        return bytes(self.payload)

    def getPacket(self):
        return bytes(self.header) + bytes(self.payload)

    def marker(self):
        return (self.header[1] >> 7) & 0x01

    def getFrameHash(self):
        import hashlib
        return hashlib.md5(self.payload).hexdigest()[:16]

    # PHÁT HIỆN FRAME KẾT THÚC VIDEO
    def isEndOfStream(self):
        """Kiểm tra xem đây có phải là frame báo kết thúc stream không"""
        # Frame kết thúc có sequence number đặc biệt (0xFFFF) hoặc payload đặc biệt
        if self.seqNum() == 0xFFFF:
            return True
        # Hoặc kiểm tra nếu payload chứa chuỗi đặc biệt
        if b'END_OF_STREAM' in self.payload:
            return True
        return False