export const isBluetoothLabel = (label: string) => /AirPods|Bluetooth|Hands[- ]?Free|HFP|Headset/i.test(label);
export const BLUETOOTH_WARNING = "这个麦克风可能来自蓝牙耳机。录音时可能切换到通话模式（部分设备降至 8kHz），音质会下降且延迟增大。建议使用内置麦克风和有线耳机。";
export async function microphoneDevices(): Promise<MediaDeviceInfo[]> {
  if (!navigator.mediaDevices?.enumerateDevices) return [];
  return (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === "audioinput");
}
