import AVFoundation

// The PySide macOS wheels do not ship the Qt permissions plugin. Request
// access in the GUI process so macOS records consent for VoxDrop itself.
@_cdecl("voxdrop_microphone_permission")
public func microphonePermission(_ request: Int32) -> Int32 {
    switch AVCaptureDevice.authorizationStatus(for: .audio) {
    case .authorized: return 1
    case .notDetermined:
        if request != 0 { AVCaptureDevice.requestAccess(for: .audio) { _ in } }
        return 0
    default: return -1
    }
}
