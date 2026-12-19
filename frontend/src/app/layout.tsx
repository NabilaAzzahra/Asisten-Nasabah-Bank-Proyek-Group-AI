import type { Metadata, Viewport } from 'next';
import 'react-date-picker/dist/DatePicker.css';
import 'react-calendar/dist/Calendar.css';
import './globals.css';

export const metadata: Metadata = {
  title: 'Nusa — Asisten Produk BNS',
  description:
    'Demo asisten produk Bank Nusantara Mandiri. Seluruh produk dan data bersifat fiktif.',
};

export const viewport: Viewport = {
  themeColor: '#0f172a',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="id">
      <body className="min-h-screen bg-paper font-sans text-ink antialiased">
        {children}
      </body>
    </html>
  );
}
