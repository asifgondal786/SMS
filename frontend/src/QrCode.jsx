import { useMemo } from 'react';
import qrcode from 'qrcode-generator';

// Renders a QR code entirely locally as an inline SVG. The CSP allows only
// self-hosted scripts and images, so no external QR service or data URL image
// is used; the matrix comes from the bundled encoder and is drawn as one path.
export default function QrCode({ value, size = 172, label = 'QR code' }) {
  const { count, path } = useMemo(() => {
    try {
      const qr = qrcode(0, 'M');
      qr.addData(value);
      qr.make();
      const modules = qr.getModuleCount();
      let d = '';
      for (let row = 0; row < modules; row += 1) {
        for (let col = 0; col < modules; col += 1) {
          if (qr.isDark(row, col)) d += `M${col},${row}h1v1h-1z`;
        }
      }
      return { count: modules, path: d };
    } catch {
      return { count: 0, path: '' };
    }
  }, [value]);

  if (!count) return null;
  const quiet = 4;
  const total = count + quiet * 2;
  return (
    <svg
      className="mfa-qr"
      width={size}
      height={size}
      viewBox={`0 0 ${total} ${total}`}
      role="img"
      aria-label={label}
      shapeRendering="crispEdges"
    >
      <rect width={total} height={total} fill="#ffffff" />
      <path d={path} transform={`translate(${quiet} ${quiet})`} fill="#111827" />
    </svg>
  );
}
