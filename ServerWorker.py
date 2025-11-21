from random import randint
import sys, traceback, threading, socket
import time

from VideoStream import VideoStream
from RtpPacket import RtpPacket

#cmt de push len

class ServerWorker:
    SETUP = 'SETUP'
    PLAY = 'PLAY'
    PAUSE = 'PAUSE'
    TEARDOWN = 'TEARDOWN'

    INIT = 0
    READY = 1
    PLAYING = 2

    OK_200 = 0
    FILE_NOT_FOUND_404 = 1
    CON_ERR_500 = 2

    def __init__(self, clientInfo):
        self.clientInfo = clientInfo
        self.state = self.INIT

    def run(self):
        threading.Thread(target=self.recvRtspRequest, daemon=True).start()

    def recvRtspRequest(self):
        """Receive RTSP request from the client."""
        try:
            connSocket = self.clientInfo['rtspSocket'][0]
        except KeyError:
            print("No rtsp socket in clientInfo")
            return

        while True:
            try:
                data = connSocket.recv(4096)
            except Exception:
                traceback.print_exc()
                break

            if not data:
                break

            try:
                text = data.decode('utf-8', errors='ignore')
                print("Data received:\n" + text)
                self.processRtspRequest(text)
            except Exception:
                traceback.print_exc()

    def processRtspRequest(self, data):
        """Process RTSP request sent from the client."""
        request_lines = [line.strip() for line in data.splitlines() if line.strip() != '']
        if not request_lines:
            return

        first_line_parts = request_lines[0].split()
        if len(first_line_parts) < 2:
            return
        requestType = first_line_parts[0].upper()
        filename = first_line_parts[1]

        seq = None
        for line in request_lines[1:6]:
            if line.upper().startswith('CSEQ'):
                parts = line.split(':', 1)
                if len(parts) == 2:
                    seq = parts[1].strip()
                break

        transport_line = None
        for line in request_lines[1:]:
            if line.upper().startswith('TRANSPORT'):
                transport_line = line
                break

        if requestType == self.SETUP:
            if self.state == self.INIT:
                print("processing SETUP")
                try:
                    self.clientInfo['videoStream'] = VideoStream(filename)
                    self.state = self.READY
                except IOError:
                    self.replyRtsp(self.FILE_NOT_FOUND_404, seq or '0')
                    return

                self.clientInfo['session'] = randint(100000, 999999)

                if transport_line and '=' in transport_line:
                    try:
                        port_str = transport_line.split('=')[-1].strip().strip('; ')
                        self.clientInfo['rtpPort'] = int(port_str)
                    except Exception:
                        traceback.print_exc()

                # Tạo RTP socket
                try:
                    self.clientInfo["rtpSocket"] = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                except Exception:
                    traceback.print_exc()
                    self.replyRtsp(self.CON_ERR_500, seq or '0')
                    return

                # Tạo event và flag
                self.clientInfo['event'] = threading.Event()
                self.clientInfo['video_finished'] = False
                self.clientInfo['frame_rate'] = 24  # Tốc độ mặc định 24 fps

                # Reply OK
                self.replyRtsp(self.OK_200, seq or '0')

                # Bắt đầu gửi frame ngay sau SETUP với tốc độ vừa phải
                print("Starting frame sender immediately after SETUP...")
                worker = threading.Thread(target=self.sendRtp, daemon=True)
                self.clientInfo['worker'] = worker
                worker.start()

        elif requestType == self.PLAY:
            if self.state == self.READY:
                print("processing PLAY")
                self.state = self.PLAYING

                # Nếu video đã kết thúc trước đó, reset lại stream
                if self.clientInfo.get('video_finished', False):
                    try:
                        self.clientInfo['videoStream'] = VideoStream(filename)
                        self.clientInfo['video_finished'] = False
                        print("Reset video stream for replay")
                    except IOError:
                        self.replyRtsp(self.FILE_NOT_FOUND_404, seq or '0')
                        return

                    # Khởi động lại sender thread
                    if 'worker' in self.clientInfo and self.clientInfo['worker'].is_alive():
                        self.clientInfo['event'].set()  # Dừng worker cũ

                    # Tạo worker mới
                    self.clientInfo['event'] = threading.Event()
                    worker = threading.Thread(target=self.sendRtp, daemon=True)
                    self.clientInfo['worker'] = worker
                    worker.start()

                self.replyRtsp(self.OK_200, seq or '0')

        elif requestType == self.PAUSE:
            if self.state == self.PLAYING:
                print("processing PAUSE")
                self.state = self.READY
                self.replyRtsp(self.OK_200, seq or '0')

        elif requestType == self.TEARDOWN:
            print("processing TEARDOWN")
            if 'event' in self.clientInfo:
                self.clientInfo['event'].set()
            self.replyRtsp(self.OK_200, seq or '0')
            if 'rtpSocket' in self.clientInfo:
                try:
                    self.clientInfo['rtpSocket'].close()
                except Exception:
                    pass

    def sendRtp(self):
        """Send RTP packets over UDP - GỬI FRAME VỚI TỐC ĐỘ VỪA PHẢI"""
        MAX_RTP_PAYLOAD = 1400
        event = self.clientInfo.get('event')
        video = self.clientInfo.get('videoStream')
        rtp_socket = self.clientInfo.get('rtpSocket')

        if not (event and video and rtp_socket):
            print("sendRtp: missing event/video/rtp_socket")
            return

        print("Frame sender started - sending frames at controlled rate...")

        # ĐIỀU KHIỂN TỐC ĐỘ GỬI FRAME
        TARGET_FPS = 24  # 24 frames per second
        FRAME_INTERVAL = 1.0 / TARGET_FPS  # ~0.0417 seconds per frame
        last_frame_time = 0
        frames_sent = 0

        while True:
            # Kiểm tra nếu có yêu cầu dừng
            if event.is_set():
                print("Frame sender stopped by event")
                break

            # ĐIỀU CHỈNH TỐC ĐỘ - Chờ đủ thời gian giữa các frame
            current_time = time.time()
            elapsed = current_time - last_frame_time
            if elapsed < FRAME_INTERVAL:
                time.sleep(FRAME_INTERVAL - elapsed)

            last_frame_time = time.time()

            try:
                data = video.nextFrame()
            except Exception:
                traceback.print_exc()
                break

            # Nếu không còn frame, DỪNG GỬI
            if not data:
                print("=== VIDEO STREAM FINISHED ===")
                self.clientInfo['video_finished'] = True
                self.state = self.READY

                # Gửi frame đặc biệt để báo kết thúc cho client
                try:
                    rtsp_info = self.clientInfo.get('rtspSocket')
                    if rtsp_info and len(rtsp_info) >= 2:
                        address = rtsp_info[1][0]
                        port = int(self.clientInfo.get('rtpPort', 0))
                        if port > 0:
                            end_packet = self.makeRtp(b'END_OF_STREAM', 0xFFFF, 1)
                            rtp_socket.sendto(end_packet, (address, port))
                            print("Sent end-of-stream notification to client")
                except Exception as e:
                    print(f"Error sending end notification: {e}")

                break

            frameNumber = video.frameNbr()
            frame_size = len(data)
            num_chunks = (frame_size + MAX_RTP_PAYLOAD - 1) // MAX_RTP_PAYLOAD

            try:
                rtsp_info = self.clientInfo.get('rtspSocket')
                if not rtsp_info or len(rtsp_info) < 2:
                    print("sendRtp: no rtspSocket address info")
                    break
                address = rtsp_info[1][0]
                port = int(self.clientInfo.get('rtpPort', 0))
                if port == 0:
                    print("sendRtp: rtpPort missing or zero")
                    break
            except Exception:
                traceback.print_exc()
                break

            # Gửi các chunks của frame hiện tại
            for i in range(num_chunks):
                if event.is_set():
                    break

                start = i * MAX_RTP_PAYLOAD
                end = min((i + 1) * MAX_RTP_PAYLOAD, frame_size)
                payload_chunk = data[start:end]
                marker_bit = 1 if (i == num_chunks - 1) else 0

                try:
                    rtp_packet = self.makeRtp(payload_chunk, frameNumber, marker_bit)
                    if isinstance(rtp_packet, str):
                        rtp_packet = rtp_packet.encode('latin1')
                    rtp_socket.sendto(rtp_packet, (address, port))
                except Exception:
                    print("Connection Error sending RTP chunk")
                    traceback.print_exc()
                    break

            frames_sent += 1
            # Log tiến độ mỗi 50 frame
            if frames_sent % 50 == 0:
                print(f"Sent {frames_sent} frames to client")

        print(f"Frame sender stopped. Total frames sent: {frames_sent}")

    def makeRtp(self, payload, frameNbr, marker=0):
        """RTP-packetize the video data."""
        version = 2
        padding = 0
        extension = 0
        cc = 0
        pt = 26  # MJPEG
        seqnum = frameNbr
        ssrc = 0

        rtpPacket = RtpPacket()
        rtpPacket.encode(version, padding, extension, cc, seqnum, marker, pt, ssrc, payload)
        return rtpPacket.getPacket()

    def replyRtsp(self, code, seq):
        """Send RTSP reply to the client."""
        if code == self.OK_200:
            reply = 'RTSP/1.0 200 OK\nCSeq: ' + seq + '\nSession: ' + str(self.clientInfo['session'])
            connSocket = self.clientInfo['rtspSocket'][0]
            connSocket.send(reply.encode())
        elif code == self.FILE_NOT_FOUND_404:
            print("404 NOT FOUND")
        elif code == self.CON_ERR_500:
            print("500 CONNECTION ERROR")