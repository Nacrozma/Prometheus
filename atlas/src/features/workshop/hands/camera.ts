/**
 * The camera, for hand tracking only. Opened on an explicit request, video only (never audio),
 * frames stay in memory and are never recorded or sent anywhere. `stopCamera` releases the device
 * (the operating system's camera light goes off).
 */

export class CameraError extends Error {
  constructor(
    public code: "denied" | "missing" | "busy" | "unsupported" | "other",
    message: string,
  ) {
    super(message);
  }
}

export function cameraError(e: unknown): CameraError {
  const name = e instanceof DOMException || (e instanceof Error && "name" in e) ? (e as Error).name : "";
  switch (name) {
    case "NotAllowedError":
    case "SecurityError":
      return new CameraError("denied", "Camera access was denied. Allow ATLAS to use the camera in your system's privacy settings, then try again.");
    case "NotFoundError":
    case "OverconstrainedError":
      return new CameraError("missing", "No camera was found. Connect one, or keep using the mouse and keyboard.");
    case "NotReadableError":
    case "AbortError":
      return new CameraError("busy", "The camera is in use by another app, or could not be started.");
    default:
      return new CameraError("other", e instanceof Error ? e.message : String(e));
  }
}

export async function startCamera(): Promise<MediaStream> {
  if (!navigator.mediaDevices?.getUserMedia) throw new CameraError("unsupported", "This system does not offer camera access to ATLAS.");
  try {
    return await navigator.mediaDevices.getUserMedia({ audio: false, video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: "user", frameRate: { ideal: 30, max: 30 } } });
  } catch (e) {
    throw cameraError(e);
  }
}

export function stopCamera(stream: MediaStream | null | undefined) {
  for (const t of stream?.getTracks() ?? []) t.stop();
}
