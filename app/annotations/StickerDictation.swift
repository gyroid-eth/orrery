import AppKit
import AVFoundation

struct StickerPCM {
    private var packet = [UInt8](repeating:0,count:641)
    private var n = 0
    private var power:Float = 0
    mutating func append(_ sample:Float) -> [UInt8]? {
        let f = sample.isFinite ? min(1,max(-1,sample)) : 0
        let bits = UInt16(bitPattern:Int16(f * 32767))
        packet[1+n*2] = UInt8(truncatingIfNeeded:bits)
        packet[2+n*2] = UInt8(bits >> 8)
        power += f*f
        n += 1
        if n != 320 { return nil }
        packet[0] = power > 320*0.018*0.018 ? 1 : 0
        power = 0
        n = 0
        return packet
    }
    mutating func tail() -> [UInt8]? {
        while n > 0 { if let frame = append(0) { return frame } }
        return nil
    }
}

// The descriptor stays alive until the reader and all queued writers leave.
private final class VoicePipe {
    let fd:Int32
    init(_ descriptor:Int32) { fd = descriptor }
    deinit { close(fd) }
    func cancel() { shutdown(fd,SHUT_RDWR) }
    func send(_ frame:[UInt8]) -> Bool {
        frame.withUnsafeBytes { bytes in
            var offset = 0
            while offset < bytes.count {
                let n = Darwin.write(fd,bytes.baseAddress!.advanced(by:offset),bytes.count-offset)
                if n <= 0 { return false }
                offset += n
            }
            return true
        }
    }
    func receive(_ ready:()->Void) -> [String:String]? {
        var bytes = Data(), buf = [UInt8](repeating:0,count:4096), first = true
        while bytes.count < 204800 {
            let n = Darwin.read(fd,&buf,buf.count)
            guard n > 0 else { return nil }
            let start = first && buf[0] == 82 ? 1 : 0
            first = false
            if start == 1 { ready() }
            bytes.append(contentsOf:buf[start..<n])
            if bytes.last == 10 { return try? JSONDecoder().decode([String:String].self,from:bytes) }
        }
        return nil
    }
}

private final class VoiceWriter {
    private let converter:AVAudioConverter
    private let output:AVAudioPCMBuffer
    private let pipe:VoicePipe
    private var pcm = StickerPCM()
    private let queue = DispatchQueue(label:"sticker.pcm")
    private let free = DispatchSemaphore(value:20)
    private let failed:()->Void
    init?(_ format:AVAudioFormat,_ pipe:VoicePipe,failed:@escaping ()->Void) {
        guard let mono = AVAudioFormat(standardFormatWithSampleRate:16000,channels:1),
              let resampler = AVAudioConverter(from:format,to:mono),
              let buffer = AVAudioPCMBuffer(pcmFormat:mono,frameCapacity:4096) else { return nil }
        converter = resampler
        output = buffer
        self.pipe = pipe
        self.failed = failed
    }
    func enqueue(_ input:AVAudioPCMBuffer) {
        guard free.wait(timeout:.now()) == .success else { failed(); return }
        guard let copy = AVAudioPCMBuffer(pcmFormat:input.format,frameCapacity:input.frameLength) else {
            free.signal(); failed(); return
        }
        copy.frameLength = input.frameLength
        let src = UnsafeMutableAudioBufferListPointer(input.mutableAudioBufferList)
        for (i,dst) in UnsafeMutableAudioBufferListPointer(copy.mutableAudioBufferList).enumerated() {
            memcpy(dst.mData!,src[i].mData!,Int(src[i].mDataByteSize))
        }
        queue.async { [self] in
            defer { free.signal() }
            if !convert(copy) { failed() }
        }
    }
    private func convert(_ buffer:AVAudioPCMBuffer?) -> Bool {
        var supplied = false
        for _ in 0..<16 {
            var error:NSError?
            let result = converter.convert(to:output,error:&error) { _,status in
                if let buffer, !supplied { supplied = true; status.pointee = .haveData; return buffer }
                status.pointee = buffer == nil ? .endOfStream : .noDataNow
                return nil
            }
            guard result != .error, let samples = output.floatChannelData?[0] else { return false }
            for i in 0..<Int(output.frameLength) {
                if let packet = pcm.append(samples[i]), !pipe.send(packet) { return false }
            }
            if result == .inputRanDry || result == .endOfStream { return true }
        }
        return false
    }
    func finish() {
        queue.async { [self] in
            guard convert(nil), pcm.tail().map(pipe.send) ?? true,
                  pipe.send([2]+[UInt8](repeating:0,count:640)) else { failed(); return }
        }
    }
}

final class StickerDictation {
    private var engine:AVAudioEngine?
    private var writer:VoiceWriter?
    private var pipe:VoicePipe?
    private var timer:Timer?
    private var done = false, finishing = false
    private var deadline = Date().addingTimeInterval(45)
    private var started:Date?
    var recording:Bool { started != nil && !finishing }
    var changed:((String)->Void)?
    var completed:((String?,String?)->Void)?

    func start(_ path:String) {
        NSWorkspace.shared.notificationCenter.addObserver(self,selector:#selector(interrupted),
            name:NSWorkspace.willSleepNotification,object:nil)
        timer = Timer.scheduledTimer(withTimeInterval:1,repeats:true) { [weak self] _ in
            guard let self else { return }
            if Date() >= self.deadline { self.end("Voice timed out. Try again.") }
            else if let start = self.started, self.recording {
                self.changed?("Recording · \(Int(-start.timeIntervalSinceNow))s")
            }
        }
        AVCaptureDevice.requestAccess(for:.audio) { [weak self] allowed in
            DispatchQueue.main.async { [weak self] in
                guard let self, !self.done else { return }
                guard allowed else { self.end("Allow microphone access in System Settings."); return }
                self.connect(path)
            }
        }
    }
    private func connect(_ path:String) {
        DispatchQueue.global(qos:.userInitiated).async { [weak self] in
            guard let fd = StickerReplies.connectEditor(path,seconds:340) else {
                DispatchQueue.main.async { [weak self] in self?.end("Voice unavailable. Check Cockpit.") }
                return
            }
            let socket = VoicePipe(fd)
            DispatchQueue.main.async { [weak self] in
                guard let self, !self.done else { socket.cancel(); return }
                self.pipe = socket
            }
            let result = socket.receive {
                DispatchQueue.main.async { [weak self] in self?.record(socket) }
            }
            DispatchQueue.main.async { [weak self] in
                guard let self, !self.done else { return }
                if self.finishing, let words = result?["text"], !words.isEmpty { self.end(nil,words) }
                else { self.end(result?["error"] ?? "Voice disconnected. Try again.") }
            }
        }
    }
    private func record(_ socket:VoicePipe) {
        guard !done, pipe === socket, StickerMask.shared.allowsVoice else { cancel(); return }
        let engine = AVAudioEngine()
        let node = engine.inputNode
        let format = node.outputFormat(forBus:0)
        guard format.sampleRate > 0, format.channelCount > 0,
              let writer = VoiceWriter(format,socket,failed:{ [weak self] in
                  DispatchQueue.main.async { [weak self] in self?.interrupted() }
              }) else { interrupted(); return }
        self.writer = writer
        self.engine = engine
        NotificationCenter.default.addObserver(self,selector:#selector(interrupted),
            name:.AVAudioEngineConfigurationChange,object:engine)
        node.installTap(onBus:0,bufferSize:1024,format:nil) { buffer,_ in writer.enqueue(buffer) }
        do { try engine.start() } catch { interrupted(); return }
        started = Date()
        deadline = Date().addingTimeInterval(300)
        changed?("Recording · 0s")
    }
    @objc private func interrupted() {
        if Thread.isMainThread { end("Microphone stopped. Try again.") }
        else { DispatchQueue.main.async { [weak self] in self?.interrupted() } }
    }
    private func stopInput() {
        NotificationCenter.default.removeObserver(self)
        engine?.inputNode.removeTap(onBus:0)
        engine?.stop()
        engine = nil
    }
    func stop() {
        guard recording, !done else { return }
        finishing = true
        stopInput()
        deadline = Date().addingTimeInterval(20)
        changed?("Transcribing…")
        writer?.finish()
    }
    func cancel() { end(nil) }
    private func end(_ error:String?,_ text:String? = nil) {
        guard !done else { return }
        done = true
        timer?.invalidate()
        stopInput()
        pipe?.cancel()
        NSWorkspace.shared.notificationCenter.removeObserver(self)
        completed?(error,text)
    }
    deinit { timer?.invalidate(); stopInput(); pipe?.cancel() }
}
