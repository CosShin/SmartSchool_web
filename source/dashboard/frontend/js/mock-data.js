// Presentation metadata and mock-only camera scene. Telemetry comes from FastAPI.
export const SENSORS = {
  temperature: { label: 'Nhiệt độ', unit: '°C', icon: 'thermometer', color: '#d98c4d', min: 0, max: 60 },
  humidity: { label: 'Độ ẩm', unit: '%', icon: 'droplets', color: '#589bc5', min: 0, max: 100 },
  light: { label: 'Ánh sáng', unit: 'lux', icon: 'sun', color: '#d6a240', min: 0, max: 2000 },
  // Uncalibrated ESP32 readings: INMP441 relative dBFS (0 is loudest) and the raw 12-bit MQ-2 ADC.
  noise: { label: 'Độ ồn', unit: 'dBFS', icon: 'audio-lines', color: '#8a81b5', min: -100, max: 0 },
  smoke: { label: 'Khói', unit: 'ADC', icon: 'cloud-fog', color: '#78948c', min: 0, max: 4095 },
};
export const ALERT_TYPES = {
  camera_fire: {label:'Nghi có lửa (camera)',icon:'flame',tone:'danger',unit:'% tín hiệu'},
  camera_smoke: {label:'Nghi có khói (camera)',icon:'cloud-fog',tone:'warning',unit:'% tín hiệu'},
  crowding: {label:'Tụ tập trong vùng (camera)',icon:'users-round',tone:'warning',unit:'người'},
  smoke: { label: 'Phát hiện khói', icon: 'flame', tone: 'danger', unit: 'ADC', sensor: 'smoke' },
  high_noise: { label: 'Độ ồn cao', icon: 'audio-lines', tone: 'warning', unit: 'dBFS', sensor: 'noise' },
  high_temperature: { label: 'Nhiệt độ cao', icon: 'thermometer', tone: 'danger', unit: '°C', sensor: 'temperature' },
  low_light: { label: 'Ánh sáng thấp', icon: 'sun', tone: 'warning', unit: 'lux', sensor: 'light' },
  esp32_offline: { label: 'ESP32 mất kết nối', icon: 'wifi-off', tone: 'danger', unit: '' },
  camera_offline: { label: 'Camera mất kết nối', icon: 'video-off', tone: 'muted', unit: '' },
  '4g_offline': { label: '4G mất kết nối', icon: 'signal-zero', tone: 'danger', unit: '' },
  mqtt_offline: { label: 'MQTT mất kết nối', icon: 'network', tone: 'danger', unit: '' },
  ai_offline: { label: 'AI mất kết nối', icon: 'scan-face', tone: 'danger', unit: '' },
};
export const DEVICES = [
  { id: 'relay1', name: 'Đèn 1', type: 'light', icon: 'lightbulb', model: 'Relay · Kênh 1', location: 'Trần phía trước', x: 39, y: 29 },
  { id: 'relay2', name: 'Đèn 2', type: 'light', icon: 'lightbulb', model: 'Relay · Kênh 2', location: 'Trần phía sau', x: 65, y: 66 },
  { id: 'temperature', name: 'Nhiệt độ & độ ẩm', type: 'sensor', icon: 'thermometer', model: 'SHT31', location: 'Tường bên trái', x: 13, y: 43 },
  { id: 'light', name: 'Cảm biến ánh sáng', type: 'sensor', icon: 'sun', model: 'BH1750', location: 'Gần cửa sổ', x: 87, y: 40 },
  { id: 'noise', name: 'Cảm biến âm thanh', type: 'sensor', icon: 'audio-lines', model: 'INMP441', location: 'Giữa phòng', x: 50, y: 49 },
  { id: 'smoke', name: 'Cảm biến khói', type: 'sensor', icon: 'cloud-fog', model: 'MQ-2', location: 'Trần phía trước', x: 67, y: 16 },
  { id: 'camera', name: 'Camera phòng học', type: 'camera', icon: 'cctv', model: 'Pi Camera · WebRTC', location: 'Góc phía trước', x: 12, y: 15 },
  { id: 'speaker', name: 'Loa cảnh báo', type: 'speaker', icon: 'volume-2', model: 'DFPlayer Mini · 3W', location: 'Tường bên phải', x: 87, y: 75 },
  { id: 'esp32', name: 'Bộ điều khiển', type: 'controller', icon: 'cpu', model: 'ESP32', location: 'Gần cửa ra vào', x: 13, y: 80 },
];
export const MOCK_FACES = [
  { name: 'Nguyễn Văn An', confidence: .98, initials: 'NA', color: 'green' },
  { name: 'Trần Bảo Ngọc', confidence: .96, initials: 'TN', color: 'blue' },
  { name: 'Lê Minh Châu', confidence: .95, initials: 'LC', color: 'purple' },
];
export const SCENE_STUDENTS = Array.from({length: 18}, (_,i) => ({ row: Math.floor(i/6), col: i%6, known: i%3 !== 2 }));
